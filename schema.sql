-- Ty&Dar: idempotentne nastavenie databazy Supabase.
-- Spustit v Supabase SQL Editor pred prvym spustenim scraperu.
-- Frontend pouziva iba publishable key; service_role ostava iba v GitHub Secrets.

SET search_path TO public, extensions;

CREATE EXTENSION IF NOT EXISTS postgis;

-- 1) Zbierky
CREATE TABLE IF NOT EXISTS public.campaigns (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    external_id TEXT UNIQUE NOT NULL,
    source_platform TEXT NOT NULL,
    source_url TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    full_story TEXT,
    image_url TEXT,
    category TEXT NOT NULL,
    recipient_type TEXT NOT NULL DEFAULT 'clovek',
    country TEXT NOT NULL CHECK (country IN ('CZ', 'SK', 'WORLD')),
    city TEXT,
    location GEOGRAPHY(Point, 4326),
    target_amount NUMERIC,
    raised_amount NUMERIC,
    currency TEXT NOT NULL DEFAULT 'EUR',
    days_left INTEGER,
    donors_count INTEGER,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'completed', 'expired', 'inactive')),
    clicks_count INTEGER NOT NULL DEFAULT 0,
    confirmed_donations INTEGER NOT NULL DEFAULT 0,
    last_seen_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Bezpecna migracia tabulky vytvorenej starsou verziou projektu.
ALTER TABLE public.campaigns ADD COLUMN IF NOT EXISTS recipient_type TEXT NOT NULL DEFAULT 'clovek';
ALTER TABLE public.campaigns ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMPTZ;
ALTER TABLE public.campaigns ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();
ALTER TABLE public.campaigns ADD COLUMN IF NOT EXISTS location GEOGRAPHY(Point, 4326);
ALTER TABLE public.campaigns ADD COLUMN IF NOT EXISTS target_amount NUMERIC;
ALTER TABLE public.campaigns ADD COLUMN IF NOT EXISTS raised_amount NUMERIC;
ALTER TABLE public.campaigns ADD COLUMN IF NOT EXISTS donors_count INTEGER;
ALTER TABLE public.campaigns ALTER COLUMN target_amount DROP DEFAULT;
ALTER TABLE public.campaigns ALTER COLUMN raised_amount DROP DEFAULT;
ALTER TABLE public.campaigns ALTER COLUMN donors_count DROP DEFAULT;

CREATE INDEX IF NOT EXISTS idx_campaigns_location ON public.campaigns USING GIST (location);
CREATE INDEX IF NOT EXISTS idx_campaigns_status ON public.campaigns (status);
CREATE INDEX IF NOT EXISTS idx_campaigns_country ON public.campaigns (country);
CREATE INDEX IF NOT EXISTS idx_campaigns_platform ON public.campaigns (source_platform);
CREATE INDEX IF NOT EXISTS idx_campaigns_last_seen ON public.campaigns (last_seen_at);

ALTER TABLE public.campaigns ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "Verejne citanie aktivnych zbierok" ON public.campaigns;
DROP POLICY IF EXISTS "Verejne citanie zbierok" ON public.campaigns;
DROP POLICY IF EXISTS "campaigns_public_select_active" ON public.campaigns;
CREATE POLICY "campaigns_public_select_active"
    ON public.campaigns
    FOR SELECT
    TO anon, authenticated
    USING (status = 'active');

GRANT USAGE ON SCHEMA public TO anon, authenticated, service_role;
GRANT SELECT ON public.campaigns TO anon, authenticated;
GRANT ALL ON public.campaigns TO service_role;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO service_role;

-- 2) Geograficky filter. Lokalna zbierka bez overenych suradnic sa do km radiusu
-- nezaradi: radsej ju nezobrazime ako nespravne lokalizovanu.
DROP FUNCTION IF EXISTS public.get_nearby_campaigns(DOUBLE PRECISION, DOUBLE PRECISION, DOUBLE PRECISION, TEXT, BOOLEAN);
CREATE FUNCTION public.get_nearby_campaigns(
    user_lat DOUBLE PRECISION,
    user_lng DOUBLE PRECISION,
    radius_km DOUBLE PRECISION DEFAULT 50,
    filter_country TEXT DEFAULT 'ALL',
    include_world BOOLEAN DEFAULT TRUE
)
RETURNS TABLE (
    id UUID,
    source_platform TEXT,
    source_url TEXT,
    title TEXT,
    summary TEXT,
    full_story TEXT,
    image_url TEXT,
    category TEXT,
    recipient_type TEXT,
    country TEXT,
    city TEXT,
    target_amount NUMERIC,
    raised_amount NUMERIC,
    currency TEXT,
    days_left INTEGER,
    donors_count INTEGER,
    clicks_count INTEGER,
    confirmed_donations INTEGER,
    distance_km DOUBLE PRECISION
)
LANGUAGE sql
STABLE
SECURITY INVOKER
SET search_path = public, extensions, pg_temp
AS $$
    SELECT
        c.id,
        c.source_platform,
        c.source_url,
        c.title,
        c.summary,
        c.full_story,
        c.image_url,
        c.category,
        c.recipient_type,
        c.country,
        c.city,
        c.target_amount,
        c.raised_amount,
        c.currency,
        c.days_left,
        c.donors_count,
        c.clicks_count,
        c.confirmed_donations,
        CASE
            WHEN c.country = 'WORLD' THEN NULL
            ELSE ROUND((ST_Distance(
                c.location,
                ST_SetSRID(ST_MakePoint(user_lng, user_lat), 4326)::geography
            ) / 1000.0)::numeric, 1)::double precision
        END AS distance_km
    FROM public.campaigns AS c
    WHERE c.status = 'active'
      AND c.category IN ('zvierata', 'deti', 'vzdelavanie', 'kriza', 'priroda')
      -- Legacy generic organisation pages and static evergreen demo records
      -- stay in storage until reviewed, but are never shown as live campaigns.
      AND c.source_url !~* '/(organizace|organizacie)/'
      AND c.external_id NOT IN (
          'dobryanjel.sk:system-pomoci',
          'dobryandel.cz:system-pomoci',
          'clovekvtisni.cz:skutecna-pomoc-svet',
          'magna.sk:humanitarna-pomoc',
          'clovekvohrozeni.sk:pomoc-vo-svete',
          'slobodazvierat.sk:utulok'
      )
      AND user_lat BETWEEN -90 AND 90
      AND user_lng BETWEEN -180 AND 180
      AND radius_km BETWEEN 1 AND 5000
      AND (
          (
              c.country = 'WORLD'
              AND (
                  filter_country = 'WORLD'
                  OR (COALESCE(filter_country, 'ALL') IN ('ALL', 'CZ', 'SK') AND include_world IS TRUE)
              )
          )
          OR
          (
              c.country IN ('CZ', 'SK')
              AND (filter_country IS NULL OR filter_country = 'ALL' OR c.country = filter_country)
              AND c.location IS NOT NULL
              AND ST_DWithin(
                  c.location,
                  ST_SetSRID(ST_MakePoint(user_lng, user_lat), 4326)::geography,
                  radius_km * 1000
              )
          )
      )
    ORDER BY
        CASE WHEN c.country = 'WORLD' THEN 1 ELSE 0 END,
        distance_km ASC NULLS LAST,
        c.days_left ASC NULLS LAST,
        c.updated_at DESC;
$$;
REVOKE ALL ON FUNCTION public.get_nearby_campaigns(DOUBLE PRECISION, DOUBLE PRECISION, DOUBLE PRECISION, TEXT, BOOLEAN) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.get_nearby_campaigns(DOUBLE PRECISION, DOUBLE PRECISION, DOUBLE PRECISION, TEXT, BOOLEAN) TO anon, authenticated;

-- 3) Udalosti a statistiky
CREATE TABLE IF NOT EXISTS public.campaign_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    campaign_id UUID NOT NULL REFERENCES public.campaigns(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL CHECK (event_type IN ('swipe_left', 'swipe_right', 'click_external', 'confirm_donation')),
    user_city TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_campaign_events_campaign ON public.campaign_events (campaign_id);
CREATE INDEX IF NOT EXISTS idx_campaign_events_created ON public.campaign_events (created_at);
ALTER TABLE public.campaign_events ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.campaign_events FROM anon, authenticated;
GRANT ALL ON public.campaign_events TO service_role;

CREATE OR REPLACE FUNCTION public.track_campaign_action(
    p_campaign_id UUID,
    p_event_type TEXT,
    p_user_city TEXT DEFAULT NULL
)
RETURNS VOID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
BEGIN
    IF p_event_type NOT IN ('swipe_left', 'swipe_right', 'click_external', 'confirm_donation') THEN
        RAISE EXCEPTION 'Unsupported campaign event';
    END IF;

    IF NOT EXISTS (SELECT 1 FROM public.campaigns WHERE id = p_campaign_id AND status = 'active') THEN
        RAISE EXCEPTION 'Campaign not found or inactive';
    END IF;

    INSERT INTO public.campaign_events (campaign_id, event_type, user_city)
    VALUES (p_campaign_id, p_event_type, LEFT(p_user_city, 120));

    IF p_event_type = 'click_external' THEN
        UPDATE public.campaigns SET clicks_count = COALESCE(clicks_count, 0) + 1, updated_at = NOW()
        WHERE id = p_campaign_id;
    ELSIF p_event_type = 'confirm_donation' THEN
        UPDATE public.campaigns SET confirmed_donations = COALESCE(confirmed_donations, 0) + 1, updated_at = NOW()
        WHERE id = p_campaign_id;
    END IF;
END;
$$;
REVOKE ALL ON FUNCTION public.track_campaign_action(UUID, TEXT, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.track_campaign_action(UUID, TEXT, TEXT) TO anon, authenticated;


-- Agregovane statistiky pre admin panel; nevystavuju jednotlive zaznamy udalosti.
CREATE OR REPLACE FUNCTION public.get_campaign_analytics()
RETURNS TABLE (
    total_clicks BIGINT,
    total_swipes BIGINT,
    confirmed_donations BIGINT,
    active_campaigns BIGINT
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
    SELECT
        COUNT(*) FILTER (WHERE event_type = 'click_external') AS total_clicks,
        COUNT(*) FILTER (WHERE event_type IN ('swipe_left', 'swipe_right')) AS total_swipes,
        COUNT(*) FILTER (WHERE event_type = 'confirm_donation') AS confirmed_donations,
        (SELECT COUNT(*) FROM public.campaigns WHERE status = 'active') AS active_campaigns
    FROM public.campaign_events;
$$;
REVOKE ALL ON FUNCTION public.get_campaign_analytics() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.get_campaign_analytics() TO anon, authenticated;

-- 4) Newsletter subscriptions. Prihlasovanie ide cez RPC, nie cez priamy upsert
-- do tabulky, aby fungovalo aj pri zapnutom RLS bez verejneho citania e-mailov.
CREATE TABLE IF NOT EXISTS public.newsletter_subscribers (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT UNIQUE NOT NULL,
    city TEXT,
    location GEOGRAPHY(Point, 4326),
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION,
    radius_km INTEGER NOT NULL DEFAULT 30,
    categories TEXT[] NOT NULL DEFAULT ARRAY['zvierata', 'deti', 'vzdelavanie', 'kriza', 'priroda'],
    frequency TEXT NOT NULL DEFAULT '15th',
    country TEXT NOT NULL DEFAULT 'ALL',
    consent_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
ALTER TABLE public.newsletter_subscribers ADD COLUMN IF NOT EXISTS latitude DOUBLE PRECISION;
ALTER TABLE public.newsletter_subscribers ADD COLUMN IF NOT EXISTS longitude DOUBLE PRECISION;
ALTER TABLE public.newsletter_subscribers ADD COLUMN IF NOT EXISTS consent_at TIMESTAMPTZ NOT NULL DEFAULT NOW();
ALTER TABLE public.newsletter_subscribers ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();
ALTER TABLE public.newsletter_subscribers ALTER COLUMN categories SET DEFAULT ARRAY['zvierata', 'deti', 'vzdelavanie', 'kriza', 'priroda'];

ALTER TABLE public.newsletter_subscribers ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "Verejne prihlasenie na newsletter" ON public.newsletter_subscribers;
DROP POLICY IF EXISTS "newsletter_public_insert" ON public.newsletter_subscribers;
REVOKE ALL ON public.newsletter_subscribers FROM anon, authenticated;
GRANT ALL ON public.newsletter_subscribers TO service_role;

CREATE OR REPLACE FUNCTION public.subscribe_newsletter(
    p_email TEXT,
    p_city TEXT,
    p_latitude DOUBLE PRECISION,
    p_longitude DOUBLE PRECISION,
    p_radius_km INTEGER,
    p_frequency TEXT,
    p_country TEXT
)
RETURNS VOID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, extensions, pg_temp
AS $$
DECLARE
    v_email TEXT;
    v_location GEOGRAPHY(Point, 4326);
    v_country TEXT;
BEGIN
    v_email := LOWER(BTRIM(COALESCE(p_email, '')));
    IF v_email !~ '^[A-Za-z0-9.!#$%&''*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$' THEN
        RAISE EXCEPTION 'Invalid email address';
    END IF;
    IF p_frequency NOT IN ('15th', '1st', 'weekly') THEN
        RAISE EXCEPTION 'Invalid newsletter frequency';
    END IF;
    IF p_radius_km IS NULL OR p_radius_km < 10 OR p_radius_km > 500 THEN
        RAISE EXCEPTION 'Radius must be between 10 and 500 km';
    END IF;
    IF p_country NOT IN ('ALL', 'CZ', 'SK', 'WORLD') THEN
        RAISE EXCEPTION 'Invalid country filter';
    END IF;
    IF (p_latitude IS NULL) <> (p_longitude IS NULL) THEN
        RAISE EXCEPTION 'Both coordinates must be supplied together';
    END IF;
    IF p_latitude IS NOT NULL AND (p_latitude NOT BETWEEN -90 AND 90 OR p_longitude NOT BETWEEN -180 AND 180) THEN
        RAISE EXCEPTION 'Invalid coordinates';
    END IF;

    IF p_latitude IS NOT NULL THEN
        v_location := ST_SetSRID(ST_MakePoint(p_longitude, p_latitude), 4326)::geography;
    ELSE
        v_location := NULL;
    END IF;
    v_country := p_country;

    INSERT INTO public.newsletter_subscribers (
        email, city, location, latitude, longitude, radius_km, frequency,
        country, consent_at, is_active, updated_at
    ) VALUES (
        v_email, LEFT(COALESCE(p_city, ''), 120), v_location, p_latitude, p_longitude,
        p_radius_km, p_frequency, v_country, NOW(), TRUE, NOW()
    )
    ON CONFLICT (email) DO UPDATE SET
        city = EXCLUDED.city,
        location = EXCLUDED.location,
        latitude = EXCLUDED.latitude,
        longitude = EXCLUDED.longitude,
        radius_km = EXCLUDED.radius_km,
        frequency = EXCLUDED.frequency,
        country = EXCLUDED.country,
        consent_at = NOW(),
        is_active = TRUE,
        updated_at = NOW();
END;
$$;
REVOKE ALL ON FUNCTION public.subscribe_newsletter(TEXT, TEXT, DOUBLE PRECISION, DOUBLE PRECISION, INTEGER, TEXT, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.subscribe_newsletter(TEXT, TEXT, DOUBLE PRECISION, DOUBLE PRECISION, INTEGER, TEXT, TEXT) TO anon, authenticated;

-- 5) Bezpecne predvolene opravnenia pre nove objekty.
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO service_role;

COMMENT ON TABLE public.campaigns IS 'Konkrete verejne zbierky importovane z povodnych kampanovych stranok; nezverejnene metriky zostavaju NULL.';
COMMENT ON COLUMN public.campaigns.last_seen_at IS 'Posledny uspesny import zaznamu scraperom.';
COMMENT ON COLUMN public.campaigns.location IS 'Overena poloha v SR/CR; bez koordinat sa lokalna zbierka nezaradi do km filtra.';
