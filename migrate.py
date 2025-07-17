#CSV'deki veriyi veritabanına tek seferlik aktarmak için

import pandas as pd
import database

CSV_PATH = "/Users/ozanozak/Downloads/muayene.csv" # Şimdilik sabit kalıcak
df = pd.read_csv(CSV_PATH)
df.columns = [col.strip().lower().replace(" ", "_") for col in df.columns]

conn = database.get_db_connection()
# DataFrame'i doğrudan SQL tablosuna aktarıyoruz.
df.to_sql('services', conn, if_exists='replace', index=False)
conn.close()

print("✅ Veriler CSV'den veritabanına başarıyla aktarıldı.")