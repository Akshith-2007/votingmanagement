import sqlite3
path = r'c:/Users/m_nar/OneDrive - Vasavi College Of Engineering/Desktop/online voting system/data/voting.db'
conn = sqlite3.connect(path)
cur = conn.cursor()
cur.execute('SELECT username, role, created_at FROM users')
rows = cur.fetchall()
print(rows)
conn.close()
