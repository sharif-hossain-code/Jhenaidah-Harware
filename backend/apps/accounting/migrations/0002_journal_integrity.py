from django.db import migrations

# Defence in depth (ADR-0011). The posting service checks the same rules; these
# triggers make PostgreSQL refuse a violation even from raw SQL or the shell:
#
# - a journal cannot be inserted as posted (its lines must exist first);
# - a journal can become posted only if it has at least two lines, its debits equal
#   its credits, its total equals them and every line's account is in the same
#   organization;
# - a posted journal cannot be updated or deleted;
# - lines of a posted journal cannot be inserted, updated or deleted.
FORWARD = """
CREATE OR REPLACE FUNCTION accounting_journal_guard() RETURNS trigger AS $$
DECLARE
    n integer;
    dr numeric;
    cr numeric;
    foreign_lines integer;
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status = 'posted' THEN
            RAISE EXCEPTION 'journals are posted after their lines are written';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.status = 'posted' THEN
        RAISE EXCEPTION 'posted journals are immutable (% blocked)', TG_OP;
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    IF NEW.status = 'posted' THEN
        SELECT count(*), coalesce(sum(debit), 0), coalesce(sum(credit), 0)
          INTO n, dr, cr
          FROM accounting_journalline WHERE entry_id = NEW.id;
        IF n < 2 THEN
            RAISE EXCEPTION 'journal % has fewer than two lines', NEW.id;
        END IF;
        IF dr <> cr OR dr <= 0 THEN
            RAISE EXCEPTION 'journal % does not balance (debit %, credit %)', NEW.id, dr, cr;
        END IF;
        IF NEW.total <> dr THEN
            RAISE EXCEPTION 'journal % total % does not equal its debits %', NEW.id, NEW.total, dr;
        END IF;
        SELECT count(*) INTO foreign_lines
          FROM accounting_journalline l JOIN accounting_account a ON a.id = l.account_id
         WHERE l.entry_id = NEW.id AND a.organization_id <> NEW.organization_id;
        IF foreign_lines > 0 THEN
            RAISE EXCEPTION 'journal % uses accounts of another organization', NEW.id;
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER accounting_journal_guard
BEFORE INSERT OR UPDATE OR DELETE ON accounting_journalentry
FOR EACH ROW EXECUTE FUNCTION accounting_journal_guard();

CREATE OR REPLACE FUNCTION accounting_journal_line_guard() RETURNS trigger AS $$
DECLARE
    parent uuid;
    parent_status text;
BEGIN
    IF TG_OP = 'DELETE' THEN
        parent := OLD.entry_id;
    ELSE
        parent := NEW.entry_id;
    END IF;
    -- FOR SHARE waits for a concurrent posting to finish and then sees its result.
    SELECT status INTO parent_status FROM accounting_journalentry WHERE id = parent FOR SHARE;
    IF parent_status = 'posted' THEN
        RAISE EXCEPTION 'lines of posted journals are immutable (% blocked)', TG_OP;
    END IF;
    IF TG_OP = 'UPDATE' AND OLD.entry_id <> NEW.entry_id THEN
        SELECT status INTO parent_status FROM accounting_journalentry
         WHERE id = OLD.entry_id FOR SHARE;
        IF parent_status = 'posted' THEN
            RAISE EXCEPTION 'lines of posted journals are immutable (% blocked)', TG_OP;
        END IF;
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER accounting_journal_line_guard
BEFORE INSERT OR UPDATE OR DELETE ON accounting_journalline
FOR EACH ROW EXECUTE FUNCTION accounting_journal_line_guard();
"""

REVERSE = """
DROP TRIGGER IF EXISTS accounting_journal_line_guard ON accounting_journalline;
DROP FUNCTION IF EXISTS accounting_journal_line_guard();
DROP TRIGGER IF EXISTS accounting_journal_guard ON accounting_journalentry;
DROP FUNCTION IF EXISTS accounting_journal_guard();
"""


class Migration(migrations.Migration):
    dependencies = [("accounting", "0001_initial")]

    operations = [migrations.RunSQL(FORWARD, REVERSE)]
