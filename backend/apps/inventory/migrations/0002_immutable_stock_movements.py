from django.db import migrations

# Defence in depth (ADR-0007): the model refuses updates and deletes, and this
# trigger makes PostgreSQL refuse them too, even from raw SQL or the shell.
# Corrections are new, reversing movements.
FORWARD = """
CREATE OR REPLACE FUNCTION stock_movement_immutable() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'inventory_stockmovement rows are immutable (% blocked)', TG_OP;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER stock_movement_no_update_delete
BEFORE UPDATE OR DELETE ON inventory_stockmovement
FOR EACH ROW EXECUTE FUNCTION stock_movement_immutable();
"""

REVERSE = """
DROP TRIGGER IF EXISTS stock_movement_no_update_delete ON inventory_stockmovement;
DROP FUNCTION IF EXISTS stock_movement_immutable();
"""


class Migration(migrations.Migration):
    dependencies = [("inventory", "0001_initial")]

    operations = [migrations.RunSQL(FORWARD, REVERSE)]
