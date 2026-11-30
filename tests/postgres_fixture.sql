-- Test schema for tests/test_ray_and_postgres.py (run as a superuser on a disposable database).
CREATE TABLE stations (id integer PRIMARY KEY, name text NOT NULL, elevation double precision, opened date, active boolean, code uuid);
CREATE TABLE "Readings" (station_id integer REFERENCES stations(id), "Taken At" timestamptz, temp numeric(5,2), "note""quoted" varchar(20), tags text[], payload jsonb, t time);
INSERT INTO stations SELECT i, 'Station ' || i, i * 12.5, date '2020-01-01' + i, i % 2 = 0, gen_random_uuid() FROM generate_series(1, 50) i;
INSERT INTO "Readings" SELECT 1 + i % 50, now() - (i || ' hours')::interval, 10 + i / 10.0, 'n' || i, ARRAY['a','b'], jsonb_build_object('k', i), '12:30' FROM generate_series(1, 2000) i;
CREATE TABLE empty_table (x int);
CREATE SCHEMA other;
CREATE TABLE other.hidden (y int);
CREATE ROLE reader LOGIN PASSWORD 'readerpw';
GRANT USAGE ON SCHEMA public TO reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO reader;
-- Objects laminate does not profile, and reports (notes/12, R11).
CREATE VIEW v_hot AS SELECT * FROM stations WHERE elevation > 300;
CREATE MATERIALIZED VIEW mv AS SELECT count(*) AS n FROM stations;
CREATE TABLE meas (id int, at date, v real) PARTITION BY RANGE (at);
CREATE TABLE meas_2025 PARTITION OF meas FOR VALUES FROM ('2025-01-01') TO ('2026-01-01');
INSERT INTO meas SELECT i, date '2025-01-01' + i, i FROM generate_series(1, 100) i;
CREATE TABLE no_key (j json, x int);
INSERT INTO no_key SELECT json_build_object('k', i), i FROM generate_series(1, 20) i;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO reader;
