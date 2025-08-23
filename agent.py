import asyncio
import datetime
from langchain_openai import ChatOpenAI
from langchain.agents import AgentExecutor, create_openai_tools_agent

from langchain.memory import ConversationBufferMemory
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from functools import partial
from schemas import ClinicCtx
from tools.appointments import create_appointment, list_appointments, modify_appointment, confirm_cancellation, find_and_confirm_cancellation
from tools.pricing import query_price
from tools.nlp import get_zemberek
from tools.misc import exit_conversation, trigger_emergency_transfer
import logging
import logger_config
from settings import settings
from observability import configure_logging
from prompts.agent_prompt import SYSTEM_PROMPT


# --- ADIM 1: "ARAÇ" (TOOL) OLUŞTURMA ---
# Fiyat sorgulama mantığımızı bir LangChain "Aracı" haline getiriyoruz.
# @tool dekoratörü, aşağıdaki fonksiyonu Ajan'ın kullanabileceği bir araca dönüştürür.
# Fonksiyonun hemen altındaki """açıklama""", Ajan'ın bu aracın ne işe yaradığını
# anlaması için en kritik yerdir.

# Zemberek gibi bağımlılıkları hazırlayalım
# Not: Conversation sınıfını sadece Zemberek motorunu kolayca başlatmak için
# yeniden kullanıyoruz. Bu yapı daha sonra iyileştirilecek.
logger = logging.getLogger(__name__)
configure_logging()
get_zemberek()
__all__ = ["create_appointment","list_appointments","modify_appointment","confirm_cancellation","find_and_confirm_cancellation","query_price", "exit_conversation"]


# --- AJAN SINIFI ---
class LangChainAgent:
    def __init__(self):
        # Ajan'ın kullanabileceği tüm araçları listele
        self.tools = [query_price, create_appointment, find_and_confirm_cancellation, confirm_cancellation, exit_conversation, list_appointments, modify_appointment, trigger_emergency_transfer]

        # Ajan'a talimat veren Prompt'u oluştur
        self.prompt = ChatPromptTemplate.from_messages([
            ("system",SYSTEM_PROMPT),

            # MessagesPlaceholder, hafızanın bu noktaya ekleneceğini belirtir.
            MessagesPlaceholder(variable_name="chat_history"),
            ("user", "{input}"),
            # agent_scratchpad, Ajan'ın kendi düşünce zincirini ve araç sonuçlarını tuttuğu yerdir.
            MessagesPlaceholder(variable_name="agent_scratchpad"),
        ])

        # Hafıza nesnesini oluştur
        self.memory = ConversationBufferMemory(
            memory_key="chat_history",   # prompt şablonunuzda da bu anahtarı kullanıyor
            return_messages=True,        # önceki Message objelerini de tutarız
            output_key="output",
            input_key="input"
        )

        # LLM'i tanımla
        self.llm = ChatOpenAI(model=settings.OPENAI_MODEL, temperature=settings.OPENAI_TEMPERATURE, timeout=settings.OPENAI_TIMEOUT, max_retries=settings.OPENAI_MAX_RETRIES,)

        # Ajan'ı ve Yürütücüyü oluştur
        # verbose=True, Ajan'ın "düşünce zincirini" terminalde görmemizi sağlar. Çok faydalıdır.
        self.agent = create_openai_tools_agent(self.llm, self.tools, self.prompt)


    async def run(self, user_input: str, clinic: ClinicCtx, user_context: str = "") -> dict:
        """Kullanıcıdan gelen metni alır ve Ajan'ı çalıştırır."""
        today_str = datetime.date.today().isoformat()

        bound_tools = []
        for tool_func in self.tools:
            # LangChain'in @tool dekoratörü `args` adında bir dict ekler
            if hasattr(tool_func, 'args') and 'clinic' in tool_func.args:
                bound_tools.append(partial(tool_func, clinic))
            else:
                bound_tools.append(tool_func)

        agent_executor = AgentExecutor(
            agent=self.agent,
            tools=bound_tools,
            memory=self.memory,
            return_intermediate_steps=True,
            verbose=True
        )
        response = await agent_executor.ainvoke({
            "input": user_input,
            "today_date": today_str,
            "user_context": user_context
        })

        # Eğer Ajan 'exit_conversation' aracını kullandıysa, özel bir durum döndür
        intermediate_steps = response.get('intermediate_steps', []) #tuple (action, observation)
        exit_tool_called = False

        if intermediate_steps:
            for action, observation in intermediate_steps:
                if hasattr(action, 'tool') and action.tool == 'exit_conversation':
                    exit_tool_called = True
                    break
                if hasattr(action, 'tool') and action.tool == 'trigger_emergency_transfer':
                    logger.warning(f"🚨 ACİL DURUM TESPİT EDİLDİ! Transfer başlatılıyor. Klinik: {clinic.id}")
                    return {"output": "Sizi acil durumlar için hekimimize aktarıyorum.", "status": "emergency"}

        if exit_tool_called:
            return {"output": response.get("output"), "status": "exit"}
        else:
            return {"output": response.get("output"), "status": "continue"}



# --- ADIM 4: TEST ETME ---
async def main():
    logger_config.setup_logging()
    logging.info("--- LangChain Ajan Sınıfı Testi Başlatıldı ---")
    agent = LangChainAgent()

    # Test senaryomuzu buraya ekliyoruz
    test_diyalogu = [
         # Senaryo 1: Başarılı sorgu
        "Kediler için muayene ücreti ne kadar?",

        # Senaryo 2: Farklı bir hayvan ve hizmet
        "Köpek kısırlaştırma ücretini öğrenebilir miyim?",

        # Senaryo 3: Hayvan türü belirtilmemiş
        "Aşı ücreti ne kadar?",

        # Senaryo 4: Veritabanında olmayan bir hizmet
        "Köpekler için tırnak kesimi ne kadar?"
    ]

    for mesaj in test_diyalogu:
        logging.info(f"---> Kullanıcı Mesajı: {mesaj}")
        response_data = await agent.run(mesaj)
        logging.info(f"<--- Ajanın Nihai Cevabı: {response_data['output']}")
        print(f"DURUM: {response_data['status']}")
        print("-" * 30)
        if response_data['status'] == 'exit':
            break

if __name__ == "__main__":
    asyncio.run(main())