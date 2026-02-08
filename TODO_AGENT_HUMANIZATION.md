# Agent Humanization TODO

> Session: 2026-01-29
> Goal: Make the Vionera voice agent feel more natural and less robotic before clinic deployment

---

## Current State Analysis

**Autonomy Level: 7/10** - Agent IS agentic (selects tools, generates responses, handles multi-step flows) but feels robotic due to:
- Temperature 0.0 (maximum determinism)
- 20 explicit rules in prompt (constraint-heavy)
- No personality guidance (only what NOT to do)
- Formal tone always (no warmth for known customers)

---

## Priority Actions

### P0 - Quick Wins (Do First)

- [ ] **Raise temperature to 0.2-0.3**
  - File: `settings.py` line with `OPENAI_TEMPERATURE`
  - Or set env var: `OPENAI_TEMPERATURE=0.2`
  - Effect: Slight natural variation without losing reliability
  - Risk: Low - 0.2 is still very consistent

- [ ] **Add personality section to prompt**
  - File: `prompts/agent_prompt.py`
  - Add at the TOP (before rules):
    ```
    ## Kişilik
    Sen Vionera, [KLİNİK ADI]'nın samimi ve yardımsever asistanısın.
    - Sıcak ama profesyonel ol
    - Kısa ve öz cevaplar ver ama soğuk olma
    - Evcil hayvan isimlerini kullan ("Pamuk'un randevusu" gibi)
    - Bilinen müşterilere daha samimi ol
    ```

- [ ] **Remove filler prohibition or soften it**
  - Current Rule 16 bans "bir saniye, kontrol ediyorum"
  - Consider: Brief acknowledgments feel human
  - Alternative: Allow ONE short filler per tool call

### P1 - Structural Improvements

- [ ] **Convert rules to examples**
  - Many rules can be shown, not told
  - Instead of: "ASLA telefon numarası uydurmayın"
  - Use: Few-shot examples showing correct behavior
  - Benefit: Shorter prompt, more natural learning

- [ ] **Differentiate known vs unknown customers**
  - File: `prompts/agent_prompt.py`
  - Add conditional tone:
    ```
    {% if is_known_customer %}
    Bu müşteri daha önce aradı. Samimi ol, "Tekrar merhaba!" de.
    {% else %}
    Yeni müşteri. Kendini tanıt, yardımcı ol.
    {% endif %}
    ```
  - Already have `is_known_customer` in user_context

- [ ] **Add empathy triggers**
  - When cancelling: "Umarım her şey yolundadır"
  - When emergency: Already transfers, but add brief comfort
  - When rescheduling: "Tabii, hayat bazen planları değiştirir"

### P2 - Advanced (Later)

- [ ] **Implement conversation memory personality**
  - Track customer interaction style preferences
  - Some customers want quick, some want chatty
  - Store in `ConversationLog.summary`

- [ ] **A/B test temperature settings**
  - Deploy with 0.0 to some, 0.2 to others
  - Measure: Call duration, task completion, customer callbacks

- [ ] **Add voice/prosody hints**
  - Vapi supports SSML
  - Add slight pauses, emphasis for natural speech
  - File: Response formatting in `voice.py`

---

## Files to Modify

| File | Change |
|------|--------|
| `settings.py` | Temperature setting |
| `prompts/agent_prompt.py` | Personality section, rule consolidation |
| `voice.py` | Known customer greeting logic |
| `tools/*.py` | Friendlier error messages |

---

## Testing Checklist

Before deploying humanization changes:

- [ ] Test emergency keywords still trigger immediate transfer
- [ ] Test identity rules still enforced (no phone modification)
- [ ] Test appointment creation/modification still works
- [ ] Test with Turkish speakers for natural phrasing
- [ ] Record 10 test calls, rate naturalness 1-5

---

## Specific Prompt Rewrite Ideas

### Current (Robotic)
```
16. **Cevap verirken kısa ve öz ol.** Gereksiz dolgu kelimeleri ("bir saniye, kontrol ediyorum" vb.) kullanma.
```

### Proposed (Human)
```
16. **Doğal ve öz ol.**
- Uzun açıklamalar yapma ama robot gibi de konuşma
- Araç çağırırken kısa bir geçiş kullanabilirsin: "Bakıyorum..." veya "Hemen kontrol ediyorum"
- Sonucu doğrudan söyle, süsleme
```

### Current (Rule-heavy identity)
```
3. KİMLİK YÖNETİMİ KURALI (EN ÖNEMLİ KURAL):
- Randevu oluştururken SADECE VE SADECE `user_context.owner.phone` değerini kullan
- Bu değeri DEĞİŞTİRMEDEN, YORUMLAMADAN, KESMeden kullan
- ASLA telefon numarası UYDURMAYACAKSIN
```

### Proposed (Same security, less alarming)
```
3. **Kimlik Doğrulama**
Randevu oluştururken telefon numarası olarak her zaman `user_context.owner.phone` kullan.
Bu numara Vapi'den otomatik geliyor ve değiştirilemez.
```

---

## Metrics to Track Post-Deployment

- Average call duration (should stay similar or decrease)
- Task completion rate (should stay same or improve)
- Repeat caller rate (proxy for satisfaction)
- Emergency transfer accuracy (must stay 100%)

---

## Notes for Future Sessions

- The agent is NOT a script bot - it has real autonomy
- Safety guardrails (emergency, identity) should NOT be relaxed
- Focus humanization on TONE not CAPABILITY
- Temperature is the single biggest lever for "feel"
- Turkish language nuances matter - test with native speakers

---

## Reference: Current Tool List

1. `query_price` - Pricing info
2. `create_appointment` - New bookings
3. `find_and_confirm_cancellation` - Step 1 of cancel
4. `confirm_cancellation` - Step 2 of cancel
5. `exit_conversation` - End call
6. `list_appointments` - Show appointments
7. `modify_appointment` - Reschedule
8. `trigger_emergency_transfer` - Critical situations
9. `query_knowledge_base` - Clinic FAQs

All tools work correctly. Humanization is about the wrapper, not the core.
