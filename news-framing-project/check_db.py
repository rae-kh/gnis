from dotenv import load_dotenv
import psycopg2, os
load_dotenv()
conn = psycopg2.connect(dbname=os.getenv("DB_NAME"), user=os.getenv("DB_USER"),
    password=os.getenv("DB_PASSWORD"), host=os.getenv("DB_HOST"), port=os.getenv("DB_PORT"))
cur = conn.cursor()
cur.execute("SELECT COUNT(*) FROM articles"); print("Articles:", cur.fetchone()[0])
cur.execute("SELECT COUNT(*) FROM article_frames"); print("Frames:  ", cur.fetchone()[0])
cur.execute("SELECT COUNT(*) FROM article_tone");  print("Tone:    ", cur.fetchone()[0])
cur.execute("SELECT country, COUNT(*) FROM articles WHERE country != 'Unknown' GROUP BY country ORDER BY 2 DESC LIMIT 8")
print("Top countries:")
for row in cur.fetchall():
    print("  " + str(row[0]) + ": " + str(row[1]))
cur.execute("SELECT query_used, COUNT(*) FROM articles GROUP BY query_used ORDER BY 2 DESC")
print("Topics:")
for row in cur.fetchall():
    print("  " + str(row[0]) + ": " + str(row[1]))
cur.close(); conn.close()
