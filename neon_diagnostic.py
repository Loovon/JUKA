from django.db import connection

print('DATABASE ENGINE:', connection.settings_dict.get('ENGINE'))

with connection.cursor() as c:
    c.execute('SELECT current_database(), current_schema(), current_user')
    print('DATABASE IDENTITY:', c.fetchone())

    c.execute('''
        SELECT schemaname, tablename
        FROM pg_tables
        WHERE tablename IN ('sellers_shop', 'sellers_advert', 'django_migrations')
        ORDER BY tablename
    ''')
    print('TABLES:', c.fetchall())

    c.execute('''
        SELECT schemaname, indexname, tablename
        FROM pg_indexes
        WHERE indexname ILIKE '%slug%'
           OR tablename IN ('sellers_shop', 'sellers_advert')
        ORDER BY schemaname, tablename, indexname
    ''')
    print('RELATED INDEXES:', c.fetchall())

    c.execute('''
        SELECT app, name
        FROM django_migrations
        WHERE app = 'sellers'
        ORDER BY name
    ''')
    print('RECORDED SELLER MIGRATIONS:', c.fetchall())
