import logging
import logger_config
from agent import LangChainAgent

def start_chat():
    """
    Kullanıcının LangChain Ajanı ile interaktif bir sohbet başlatmasını sağlar.
    """

    logger_config.setup_logging()
    logging.info("🤖 Asistan başlatılıyor...")
    agent = LangChainAgent()
    logging.info("✅ LangChain Ajanı hazır. Sohbet için 'çıkış' yazabilirsiniz.")

    print("\n--- Veteriner Asistan Sohbeti ---")
    print("Merhaba! Size nasıl yardımcı olabilirim? (Çıkmak için 'çıkış' yazın)")

    while True:
        try:
                user_input = input("👤Siz: ")

                if not user_input:
                    continue

                response_data = agent.run(user_input)
                response_text = response_data.get('output')
                status = response_data.get('status')

                print(f"🤖 Asistan: {response_text}")

                if status == 'exit':
                    print("\n👋 Hoşça kalın!")
                    break

        except (KeyboardInterrupt, EOFError):
            # Control+C veya Control+D ile çıkış yapıldığında
            print("\n👋 Hoşça kalın!")
            break

if __name__ == "__main__":
    start_chat()


