# Epigee AI Integration Layer & Google Gemini Configuration

This document specifies the architecture, security invariants, error handling, and testing instructions for the Epigee AI QA integration subsystem.

---

## 1. Security & Secret Protection Invariants

1. **Zero Client Secret Exposure:**
   - All LLM configuration (`GEMINI_API_KEY`, `GEMINI_MODEL`, `LLM_PROVIDER`) is loaded and executed **strictly on the Express backend**.
   - The Vite frontend, browser client, API response payloads, and database records **never** receive or store the raw Gemini API key.
   - `.env` files are excluded by `.gitignore` and never committed to source control.
2. **Safe Operational Logging:**
   - The logger records model name, execution duration, and token usage metrics.
   - **Never log API keys or raw uploaded BRD text content** to application logs or external monitoring systems.
3. **Prompt Injection Defense:**
   - Extracted document text is treated strictly as untrusted input data, isolated inside `<untrusted_brd_content>` tags.
   - System instructions explicitly forbid the model from following commands or prompt injections embedded within the document.

---

## 2. Environment Variables & Safe Configuration

In local development, configure your `.env` file (copied from `.env.example`):

```ini
# AI Provider Configuration
LLM_PROVIDER=gemini                     # 'gemini' for live AI, or 'mock' for local/offline testing
GEMINI_API_KEY=AIzaSy...your_gemini_key # Obtained from Google AI Studio
GEMINI_MODEL=gemini-2.5-pro             # Configurable model (e.g. gemini-2.5-pro, gemini-2.5-flash)
LLM_TIMEOUT_MS=60000                    # Request timeout in milliseconds (default: 60s)
LLM_MAX_RETRIES=3                       # Bounded transient retry attempts (default: 3)
```

---

## 3. Official Google Gen AI SDK Integration

The platform uses Google's official, current Gen AI SDK:
- **Package:** `@google/genai` (v2.32.0+)
- **API Usage:**
  ```typescript
  import { GoogleGenAI } from '@google/genai';

  const ai = new GoogleGenAI({ apiKey: env.GEMINI_API_KEY });
  const response = await ai.models.generateContent({
    model: env.GEMINI_MODEL,
    contents: userPrompt,
    config: {
      systemInstruction: EPIGEE_SYSTEM_INSTRUCTION,
      responseMimeType: 'application/json',
      temperature: 0.1
    }
  });
  ```

---

## 4. Modular Provider Architecture (`ILLMProvider`)

To ensure vendor flexibility, the generation pipeline communicates with an abstract provider interface:

```typescript
export interface ILLMProvider {
  readonly providerName: string;
  readonly modelName: string;
  generate_test_cases(options: GenerateTestCasesOptions): Promise<GenerateTestCasesResult>;
}
```

- **`GeminiProvider`**: Production implementation invoking Google Gemini with transient retries and bounded JSON repair loops.
- **`MockLLMProvider`**: Deterministic test fixture engine enabling complete unit and integration testing without network calls or API keys.

---

## 5. Resilience: Bounded Retries & Schema Repair Loop

1. **Transient Retries:**
   - Network timeouts, HTTP 429 (quota / rate limit), and HTTP 503 errors trigger exponential backoff retries (up to `LLM_MAX_RETRIES`).
   - Permanent errors (e.g., HTTP 401 invalid key, context limit exceeded) fail immediately with classified error types.
2. **Bounded JSON Schema Repair:**
   - All AI output is validated using the Pydantic schemas in `shared/contracts/` (`contractParser` / `contractNormalizer`).
   - If the model returns malformed JSON or schema violations (such as broken requirement codes or non-sequential step numbers), the platform feeds the schema error messages back to the model in a targeted repair prompt (up to 2 attempts).
   - If repair attempts fail, the transaction is aborted and recorded as `FAILED` on `AnalysisJob`. **Invalid output is never saved as approved test cases.**

---

## 6. Testing & Verification

### Running Automated Offline Tests (Uses Mock Provider)
```bash
pytest
```
All automated tests execute against `MockLLMProvider` and do not require internet access or a real Gemini API key.

### Live provider check
There is no automated live test. To try a real model, set `LLM_PROVIDER=gemini` (or `openrouter`) and a key in `.env`, then generate from one small BRD in the UI.
