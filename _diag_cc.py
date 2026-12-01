import sqlite3

con = sqlite3.connect('file:nucleus.db?mode=ro', uri=True)
con.row_factory = sqlite3.Row
for t in ('caja_chica_solicitudes', 'caja_chica_items'):
    cols = [r[1] for r in con.execute('PRAGMA table_info(%s)' % t)]
    print(t, cols)
    n = con.execute('select count(*) from %s' % t).fetchone()[0]
    print(' filas:', n)
for col in ('tipo_gasto', 'concepto', 'descripcion'):
    try:
        rows = list(con.execute("select %s, count(*) c from caja_chica_items where lower(%s) like '%%viatic%%' group by %s order by c desc" % (col, col, col)))
    except Exception as e:
        continue
    print('col', col, '->', [(r[0], r[1]) for r in rows][:30])
