# test_rag_tool.py
import asyncio
import json
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tools.knowledge import query_knowledge_base


async def main():
    print("--- RAG Tool Birim Testi Başladı ---")

    # --- Test 1: 'default' kliniği için otopark sorgusu ---
    print("\n[TEST 1] 'default' kliniği sorgulanıyor...")
    result_default_str = await query_knowledge_base.ainvoke({
        "clinic_id": "default",
        "user_query": "Otoparkınız var mı?"
    })
    result_default = json.loads(result_default_str)
    print("Gelen Cevap:", result_default)
    # Doğrulama: 'default' kliniğine ait "ücretsiz otopark" bilgisini içermeli
    assert "ücretsiz otopark mevcuttur" in result_default['snippets'][0]['text']
    print("✅ BAŞARILI: 'default' kliniği için doğru bilgi bulundu.")

    # --- Test 2: 'klinik_b' kliniği için otopark sorgusu ---
    print("\n[TEST 2] 'klinik_b' kliniği sorgulanıyor...")
    result_b_str = await query_knowledge_base.ainvoke({
        "clinic_id": "klinik_b",
        "user_query": "Otoparkınız var mı?"
    })
    result_b = json.loads(result_b_str)
    print("Gelen Cevap:", result_b)
    # Doğrulama: 'klinik_b' kliniğine ait "otoparkı yoktur" bilgisini içermeli
    assert "otoparkı yoktur" in result_b['snippets'][0]['text']
    print("✅ BAŞARILI: 'klinik_b' kliniği için doğru bilgi bulundu ve veri sızıntısı olmadı.")

    # --- Test 3: Alakasız bir sorgu (Cevaplanabilirlik Filtresi Testi) ---
    print("\n[TEST 3] Alakasız sorgu yapılıyor...")
    result_irrelevant_str = await query_knowledge_base.ainvoke({
        "clinic_id": "default",
        "user_query": "Türkiye'nin başkenti neresidir?"
    })
    result_irrelevant = json.loads(result_irrelevant_str)
    print("Gelen Cevap:", result_irrelevant)
    # Doğrulama: Hata mesajı içermeli
    assert "error" in result_irrelevant
    print("✅ BAŞARILI: Alakasız sorgu için doğru şekilde hata mesajı döndü.")

    print("\n--- Tüm Birim Testleri Başarıyla Tamamlandı! ---")

if __name__ == "__main__":
    asyncio.run(main())