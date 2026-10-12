from django.db import connection

with connection.cursor() as c:
    for table in ('sellers_shop', 'sellers_advert'):
        c.execute('''
            SELECT column_name, data_type, is_nullable
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = %s
            ORDER BY ordinal_position
        ''', [table])
        print(f'\n{table} COLUMNS:', c.fetchall())

        c.execute(f'SELECT COUNT(*) FROM "{table}"')
        print(f'{table} ROW COUNT:', c.fetchone()[0])

    c.execute('''
        SELECT app, name
        FROM django_migrations
        WHERE app = 'sellers'
        ORDER BY name
    ''')
    print('\nRECORDED SELLER MIGRATIONS:', c.fetchall())

    c.execute('''
        SELECT indexname, tablename, indexdef
        FROM pg_indexes
        WHERE schemaname = 'public'
          AND tablename IN ('sellers_shop', 'sellers_advert')
          AND indexdef ILIKE '%slug%'
        ORDER BY tablename, indexname
    ''')
    print('\nSLUG INDEXES:', c.fetchall())
