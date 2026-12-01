-- Synthetic demo data. No real people. One statement per line (the simulated engine relies on it).
CREATE TABLE customers (id integer PRIMARY KEY, name text NOT NULL, email text NOT NULL);
INSERT INTO customers (id, name, email) VALUES (1, 'Ana Example', 'ana@example.test');
INSERT INTO customers (id, name, email) VALUES (2, 'Bruno Sample', 'bruno@example.test');
INSERT INTO customers (id, name, email) VALUES (3, 'Carla Demo', 'carla@example.test');
INSERT INTO customers (id, name, email) VALUES (4, 'Diogo Fake', 'diogo@example.test');
INSERT INTO customers (id, name, email) VALUES (5, 'Eva Synthetic', 'eva@example.test');
CREATE TABLE orders (id integer PRIMARY KEY, customer_id integer NOT NULL REFERENCES customers (id), status text NOT NULL, total_cents integer NOT NULL);
INSERT INTO orders (id, customer_id, status, total_cents) VALUES (1001, 1, 'paid', 1999);
INSERT INTO orders (id, customer_id, status, total_cents) VALUES (1002, 1, 'paid', 2500);
INSERT INTO orders (id, customer_id, status, total_cents) VALUES (1009, 3, 'pending', 100);
INSERT INTO orders (id, customer_id, status, total_cents) VALUES (1004, 2, 'pending', 1200);
INSERT INTO orders (id, customer_id, status, total_cents) VALUES (1005, 4, 'paid', 8000);
INSERT INTO orders (id, customer_id, status, total_cents) VALUES (1006, 5, 'refunded', 3150);
INSERT INTO orders (id, customer_id, status, total_cents) VALUES (1007, 2, 'paid', 990);
INSERT INTO orders (id, customer_id, status, total_cents) VALUES (1008, 3, 'pending', 5600);
