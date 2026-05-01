import asyncio
import datetime
import logging
import logger_config
from time import perf_counter

from langchain_openai import ChatOpenAI
from langchain.agents import AgentExecutor, create_openai_tools_agent
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.messages import BaseMessage

from functools import partial
from schemas import ClinicCtx
from tools.appointments import create_appointment, list_appointments, modify_appointment, confirm_cancellation, find_and_confirm_cancellation
from tools.pricing import query_price, query_price_beauty
from tools.nlp import get_zemberek
from tools.misc import exit_conversation, trigger_emergency_transfer, request_callback
from tools.knowledge import query_knowledge_base
from tools.university_vets import list_vets, list_vet_slots
from tools.university_appointments import (
    cancel_university_appointment,
    change_university_appointment,
    create_university_appointment,
    list_university_appointments,
)


from settings import settings
from observability import configure_logging
from prompts.agent_prompt import SYSTEM_PROMPT
from prompts.agent_prompt_beauty import BEAUTY_SYSTEM_PROMPT
from prompts.agent_prompt_university import UNIVERSITY_SYSTEM_PROMPT
from context import clinic_context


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
try:
    get_zemberek()
except Exception:
    logger.warning("Zemberek init failed, continuing without morphology")
__all__ = [
    "create_appointment",
    "list_appointments",
    "modify_appointment",
    "confirm_cancellation",
    "find_and_confirm_cancellation",
    "query_price",
    "exit_conversation",
    "request_callback",
]


# --- AJAN SINIFI ---
class LangChainAgent:
    def __init__(self, business_type: str = "vet"):
        self.business_type = business_type

        # İş türüne göre araçları ve prompt'u seç
        if business_type == "beauty":
            system_prompt = BEAUTY_SYSTEM_PROMPT
            self.tools = [
                query_price_beauty, create_appointment,
                find_and_confirm_cancellation, confirm_cancellation,
                exit_conversation, list_appointments, modify_appointment,
                query_knowledge_base, request_callback
            ]
        elif business_type == "university_vet":
            system_prompt = UNIVERSITY_SYSTEM_PROMPT
            self.tools = [
                list_vets,
                list_vet_slots,
                list_university_appointments,
                create_university_appointment,
                change_university_appointment,
                cancel_university_appointment,
                exit_conversation,
            ]
        else:
            system_prompt = SYSTEM_PROMPT
            self.tools = [
                query_price, create_appointment,
                find_and_confirm_cancellation, confirm_cancellation,
                exit_conversation, list_appointments, modify_appointment,
                trigger_emergency_transfer, query_knowledge_base
            ]

        # Ajan'a talimat veren Prompt'u oluştur
        self.prompt = ChatPromptTemplate.from_messages([
            ("system", system_prompt + "\n\nGeçmiş Özet Hafıza (long-term memory):\n{long_term_memory}"),

            # MessagesPlaceholder, hafızanın bu noktaya ekleneceğini belirtir.
            MessagesPlaceholder(variable_name="chat_history"),
            ("user", "{input}"),
            # agent_scratchpad, Ajan'ın kendi düşünce zincirini ve araç sonuçlarını tuttuğu yerdir.
            MessagesPlaceholder(variable_name="agent_scratchpad"),
        ])

        # LLM'i tanımla
        self.llm = ChatOpenAI(model=settings.OPENAI_MODEL,
                              temperature=settings.OPENAI_TEMPERATURE,
                              timeout=settings.OPENAI_TIMEOUT,
                              max_retries=settings.OPENAI_MAX_RETRIES,
                              )

        # Ajan'ı ve Yürütücüyü oluştur
        # Keep LangChain's verbose traces off outside DEBUG; we log a compact tool sequence below.
        self.agent = create_openai_tools_agent(self.llm, self.tools, self.prompt)
        self.agent_executor = AgentExecutor(
            agent=self.agent,
            tools=self.tools,
            return_intermediate_steps=True,
            verbose=settings.DEBUG,
            max_iterations=7  # Bir kullanıcı mesajını işlerken maksimum 7 tool çağrısı yapabilir
        )

    async def run(
        self,
        user_input: str,
        clinic: ClinicCtx,
        chat_history: list[BaseMessage] | None,
        long_term_memory: str,
        user_context: str = "",
    ) -> dict:
        """Kullanıcıdan gelen metni alır ve Ajan'ı çalıştırır."""
        token = clinic_context.set(clinic)
        
        # Caller supplies history (multi-user safe). Keep last N messages to bound tokens.
        MAX_HISTORY_MESSAGES = 20
        history = list(chat_history or [])
        if len(history) > MAX_HISTORY_MESSAGES:
            history = history[-MAX_HISTORY_MESSAGES:]
        
        # Timezone-aware bugünkü tarihi al (Europe/Istanbul)
        try:
            from zoneinfo import ZoneInfo
            tz = ZoneInfo(clinic.timezone)
        except:
            import pytz
            tz = pytz.timezone(clinic.timezone)
        today_str = datetime.datetime.now(tz=tz).date().isoformat()
        t0 = perf_counter()

        logger.info(
            "Agent start business_type=%s clinic_id=%s history_messages=%s memory_present=%s user_context_present=%s today=%s",
            self.business_type,
            clinic.id,
            len(history),
            bool(long_term_memory),
            bool(user_context),
            today_str,
        )

        try:
            response = await self.agent_executor.ainvoke({
                "input": user_input,
                "chat_history": history,
                "long_term_memory": long_term_memory or "",
                "today_date": today_str,
                "user_context": user_context,
                "clinic_name": clinic.id,
            })
        finally:
            # 3. Görev bittiğinde bağlamı temizle ki başka aramaları etkilemesin
            clinic_context.reset(token)

        # Eğer Ajan 'exit_conversation' aracını kullandıysa, özel bir durum döndür
        intermediate_steps = response.get('intermediate_steps', []) #tuple (action, observation)
        exit_tool_called = False
        emergency_tool_called = False
        tool_names: list[str] = []

        if intermediate_steps:
            for action, observation in intermediate_steps:
                tool_name = getattr(action, "tool", None)
                if tool_name:
                    tool_names.append(tool_name)
                if tool_name == 'exit_conversation':
                    exit_tool_called = True
                if tool_name == 'trigger_emergency_transfer':
                    emergency_tool_called = True
                    logger.warning(f"🚨 ACİL DURUM TESPİT EDİLDİ! Transfer başlatılıyor. Klinik: {clinic.id}")

        if emergency_tool_called:
            status = "emergency"
        elif exit_tool_called:
            status = "exit"
        else:
            status = "continue"

        output = response.get("output")
        logger.info(
            "Agent finish business_type=%s clinic_id=%s status=%s tools=%s steps=%s duration_ms=%.1f output_chars=%s",
            self.business_type,
            clinic.id,
            status,
            tool_names,
            len(intermediate_steps),
            (perf_counter() - t0) * 1000,
            len(output or ""),
        )
        return {"output": output, "status": status}

# --- ADIM 4: TEST ETME ---
async def main():
    logger_config.setup_logging()
    logging.info("--- LangChain Agent Etkileşimli Test Modu ---")
    agent = LangChainAgent()

    # Test için şimdilik 'default' kliniğini kullanalım
    from schemas import default_clinic_ctx
    test_clinic_context = default_clinic_ctx()
    print(f"Test Kliniği: {test_clinic_context.id}. Çıkmak için 'exit' yazın.")

    while True:
        user_input = input("Siz: ")
        if user_input.lower() == 'exit':
            print("Görüşmek üzere!")
            break

        response_data = await agent.run(
            user_input,
            clinic=test_clinic_context,
            chat_history=[],
            long_term_memory="",
        )
        print(f"Agent: {response_data['output']}")
        print("-" * 30)


if __name__ == "__main__":
    asyncio.run(main())
