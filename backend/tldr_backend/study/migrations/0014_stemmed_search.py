"""Rebuild both search indexes with stemming so "enzyme" finds "enzymes"."""
from django.db import migrations

PAGE = "CREATE VIRTUAL TABLE study_page_fts USING fts5(text, course UNINDEXED{})"
CONTENT = "CREATE VIRTUAL TABLE study_content_fts USING fts5(text, course UNINDEXED, source UNINDEXED, revision UNINDEXED, block UNINDEXED{})"
FILL_PAGE = """INSERT INTO study_page_fts(rowid,text,course)
    SELECT page.id,page.text,source.course_id FROM study_page page JOIN study_source source ON source.id=page.source_id"""
FILL_CONTENT = """INSERT INTO study_content_fts(rowid,text,course,source,revision,block)
    SELECT item.id,item.text,source.course_id,item.source_id,item.revision_id,item.block_id
    FROM study_contentsearchprojection item JOIN study_source source ON source.id=item.source_id"""


def statements(options):
    return ["DROP TABLE IF EXISTS study_page_fts", PAGE.format(options), FILL_PAGE,
            "DROP TABLE IF EXISTS study_content_fts", CONTENT.format(options), FILL_CONTENT]


class Migration(migrations.Migration):
    dependencies = [("study", "0013_lesson_study_scope")]
    operations = [migrations.RunSQL(statements(", tokenize='porter unicode61'"), statements(""))]
