-- The ops service's tests get a database of their own, emptied before each test, so they never
-- touch the Live Mission's Logbook. Runs once, when the ops-data volume is first created.
CREATE DATABASE thrax_test OWNER thrax;
