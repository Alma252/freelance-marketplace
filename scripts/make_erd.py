"""
Draws the ERD from the real database, so the picture always matches the tables.

    cd FreelanceMarketplace
    python ../scripts/make_erd.py > ../docs/erd.dot
    dot -Tpng -Gdpi=110 ../docs/erd.dot -o ../docs/erd.png      # Graphviz
"""
import os
import sys
from html import escape

sys.path.insert(0, os.getcwd())
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "FreelanceMarketplace.settings")
import django  # noqa: E402

django.setup()
from django.db import connection  # noqa: E402

GROUPS = {
    "Accounts and profiles": ("#e8f1fb", [
        "users", "admins", "profiles_user", "user_skills", "skills", "portfolio_items",
        "certificates", "work_experiences", "educations"]),
    "Projects and hiring": ("#e6f5ec", [
        "projects", "project_categories", "project_skills", "categories", "proposals",
        "offers", "milestones", "contracts",
        "wallets", "wallet_transactions", "escrows", "disputes",
        "saved_projects", "invitations", "interviews", "interview_slots",
        "project_embeddings"]),
    "Workspace": ("#fff4df", [
        "conversations", "messages", "deliveries", "revision_requests", "reviews"]),
    "Platform": ("#f6ebf8", [
        "notifications", "reports", "user_status_changes", "ai_conversations", "ai_messages"]),
}
SHORT = {"timestamp with time zone": "timestamptz", "character varying": "varchar"}

with connection.cursor() as cursor:
    cursor.execute("""
        SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull,
               EXISTS (SELECT 1 FROM pg_constraint k WHERE k.conrelid = c.oid
                       AND k.contype = 'p' AND a.attnum = ANY (k.conkey))
        FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid
        WHERE c.relkind = 'r' AND c.relnamespace = 'public'::regnamespace
          AND a.attnum > 0 AND NOT a.attisdropped
        ORDER BY c.relname, a.attnum""")
    tables = {}
    for table, *column in cursor.fetchall():
        tables.setdefault(table, []).append(column)
    cursor.execute("""
        SELECT k.conrelid::regclass::text, k.confrelid::regclass::text, a.attname,
               EXISTS (SELECT 1 FROM pg_constraint u WHERE u.conrelid = k.conrelid
                       AND u.contype IN ('p', 'u') AND u.conkey = ARRAY[k.conkey[1]])
        FROM pg_constraint k
        JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = k.conkey[1]
        WHERE k.contype = 'f' ORDER BY 1, 3""")
    links = cursor.fetchall()

known = {t for _, names in GROUPS.values() for t in names}
technical = {t for t in tables if t.startswith(("django_", "auth_")) or t == "schema_migrations"}
if missing := set(tables) - known - technical:
    sys.exit(f"Add these tables to GROUPS: {sorted(missing)}")
foreign = {(table, column) for table, _, column, _ in links}

print('digraph erd {\n rankdir=LR; nodesep=0.3; ranksep=1.6; bgcolor="white";')
print(' node [shape=plain, fontname="Helvetica", fontsize=11];')
print(' edge [color="#5b6b7c", arrowsize=0.8, dir=both];')
for number, (label, (color, names)) in enumerate(GROUPS.items()):
    print(f' subgraph cluster_{number} {{ label="{label}"; fontname="Helvetica-Bold"; '
          f'fontsize=16; style="rounded,filled"; color="{color}"; margin=18;')
    for name in names:
        rows = ""
        for column, kind, required, primary in tables[name]:
            for long, short in SHORT.items():
                kind = kind.replace(long, short)
            mark = "PK " if primary else ""
            mark += "FK" if (name, column) in foreign else ""
            title = f"<b>{column}</b>" if primary else column
            rows += (f'<tr><td align="left" port="{column}"><font color="#16834e">{mark.strip() or " "}</font></td>'
                     f'<td align="left">{title}</td><td align="left">'
                     f'<font color="#6b7785">{escape(kind)}{"" if required else " ?"}</font></td></tr>')
        print(f'  {name} [label=<<table border="1" cellborder="0" cellspacing="0" cellpadding="3" '
              f'bgcolor="white" color="#5b6b7c"><tr><td colspan="3" bgcolor="#1d2b3a">'
              f'<font color="white"><b>{name}</b></font></td></tr>{rows}</table>>];')
    print(" }")
for table, target, column, unique in links:
    if table not in technical:
        # crow's foot: many rows (or at most one, when the column is unique) to one row
        end = "teeodot" if unique else "crowodot"
        print(f" {target}:e -> {table}:{column}:w [arrowtail=tee, arrowhead={end}];")
print("}")
