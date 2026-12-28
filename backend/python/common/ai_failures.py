"""Request-scoped failure messages, including generators consumed after dispatch."""
from contextvars import ContextVar

from starlette.datastructures import Headers

from common.locale import ACCEPT_LANGUAGE, DEFAULT_LANGUAGE, resolve_locale

_language = ContextVar("ai_failure_locale", default=DEFAULT_LANGUAGE)


class AiFailureLocaleMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        token = _language.set(resolve_locale(Headers(scope=scope).get(ACCEPT_LANGUAGE)))
        try:
            await self.app(scope, receive, send)
        finally:
            _language.reset(token)


MESSAGES = {
    "chat": {
        "zh-CN": "AI对话处理失败，请稍后重试",
        "en-US": "The AI chat failed. Please try again later.",
        "it-IT": "La chat con l’AI non è riuscita. Riprova più tardi.",
    },
    "processing": {
        "zh-CN": "处理失败，请稍后重试",
        "en-US": "Processing failed. Please try again later.",
        "it-IT": "Elaborazione non riuscita. Riprova più tardi.",
    },
    "platform": {
        "zh-CN": "AI 分析没有发出：平台账号不能直接对工厂数据做 AI 分析",
        "en-US": "Analysis was not sent. Platform accounts cannot directly analyse factory data with AI.",
        "it-IT": "Analisi non inviata. Gli account della piattaforma non possono analizzare direttamente i dati della fabbrica con l’AI.",
    },
    "factory": {
        "zh-CN": "AI 分析没有发出：无法确定这份数据属于哪家工厂，请登录后重试",
        "en-US": "Analysis was not sent because the factory could not be identified. Sign in and try again.",
        "it-IT": "Analisi non inviata perché non è stato possibile identificare la fabbrica. Accedi e riprova.",
    },
    "privacy": {
        "zh-CN": "AI 分析没有发出：发给模型前的脱敏没有完成，请稍后重试",
        "en-US": "Analysis was not sent because sensitive data could not be removed. Please try again later.",
        "it-IT": "Analisi non inviata perché non è stato possibile rimuovere i dati sensibili. Riprova più tardi.",
    },
    "decision": {
        "zh-CN": "云端决策模型已停用",
        "en-US": "The cloud decision model is disabled.",
        "it-IT": "Il modello decisionale cloud è disattivato.",
    },
    "rerank": {
        "zh-CN": "文档重排暂不可用：已停用云端模型，本地没有可用的重排模型",
        "en-US": "Document reranking is unavailable. Cloud models are disabled and no local reranker is available.",
        "it-IT": "Riordinamento dei documenti non disponibile. I modelli cloud sono disattivati e non esiste un’alternativa locale.",
    },
    "quota": {
        "zh-CN": "知识库问答暂不可用：云端聊天模型额度已用完，本地模型也未能回答，请稍后再试。",
        "en-US": "The cloud chat quota is exhausted and local AI could not answer. Please try again later.",
        "it-IT": "La quota della chat cloud è esaurita e l’AI locale non ha potuto rispondere. Riprova più tardi.",
    },
    "local_unavailable": {
        "zh-CN": "AI 服务暂时不可用，请联系管理员。",
        "en-US": "The AI service is temporarily unavailable. Please contact your administrator.",
        "it-IT": "Il servizio AI è temporaneamente non disponibile. Contatta l’amministratore.",
    },
    "busy": {
        "zh-CN": "AI 正忙，请稍后再试",
        "en-US": "AI is busy. Please try again later.",
        "it-IT": "L’AI è occupata. Riprova più tardi.",
    },
    "unavailable": {
        "zh-CN": "AI服务暂时不可用，请稍后重试",
        "en-US": "The AI service is temporarily unavailable. Please try again later.",
        "it-IT": "Il servizio AI è temporaneamente non disponibile. Riprova più tardi.",
    },
    "miniService": {
        "zh-CN": "本地 AI 通道暂时不可用，请稍后重试",
        "en-US": "Local AI is temporarily unavailable. Please try again later.",
        "it-IT": "L’AI locale è temporaneamente non disponibile. Riprova più tardi.",
    },
    "miniIncomplete": {
        "zh-CN": "本地 AI 回答未完整完成，请重试",
        "en-US": "The local AI response was incomplete. Please try again.",
        "it-IT": "La risposta dell’AI locale è incompleta. Riprova.",
    },
    "MINI_TIMEOUT": {
        "zh-CN": "本地 AI 响应超时，请重试",
        "en-US": "Local AI timed out. Please try again.",
        "it-IT": "L’AI locale non ha risposto in tempo. Riprova.",
    },
    "MINI_BUSY": {
        "zh-CN": "本地 AI 正忙，请稍后重试",
        "en-US": "Local AI is busy. Please try again later.",
        "it-IT": "L’AI locale è occupata. Riprova più tardi.",
    },
    "MINI_KB_UNAVAILABLE": {
        "zh-CN": "食品知识库暂时无法查询，本次未能核实出处，请稍后重试。",
        "en-US": "The food knowledge base is unavailable. Sources could not be verified. Please try again later.",
        "it-IT": "La banca dati alimentare non è disponibile. Non è stato possibile verificare le fonti. Riprova più tardi.",
    },
    "MINI_UNAVAILABLE": {
        "zh-CN": "本地 AI 没能回答：本地模型服务连不上或返回了无法使用的内容，请稍后重试",
        "en-US": "Local AI could not be reached or returned an invalid response. Please try again later.",
        "it-IT": "L’AI locale non è raggiungibile o ha restituito una risposta non valida. Riprova più tardi.",
    },
    "vision": {
        "zh-CN": "图片识别暂不可用：已停用云端模型，本地没有可用的视觉模型",
        "en-US": "Image recognition is unavailable. Cloud models are disabled and no local vision model is available.",
        "it-IT": "Riconoscimento immagini non disponibile. I modelli cloud sono disattivati e manca un modello visivo locale.",
    },
    "disabled": {
        "zh-CN": "此功能暂不可用，已停用云端模型，本地没有可用的替代模型",
        "en-US": "This feature is unavailable. Cloud models are disabled and there is no local alternative.",
        "it-IT": "Funzione non disponibile. I modelli cloud sono disattivati e non ci sono alternative locali.",
    },
    "redaction": {
        "zh-CN": "AI 请求在发送前脱敏失败，已拦截，未发送任何内容",
        "en-US": "The AI request was blocked because sensitive data could not be removed. Nothing was sent.",
        "it-IT": "La richiesta è stata bloccata perché non è stato possibile rimuovere i dati sensibili. Nessun dato è stato inviato.",
    },
    "visionUnavailable": {
        "zh-CN": "视觉识别模型暂时不可用",
        "en-US": "Image recognition is temporarily unavailable.",
        "it-IT": "Il riconoscimento immagini è temporaneamente non disponibile.",
    },
    "analyst_config": {
        "zh-CN": "本地模型配置不可用，未展示未经验证的解读",
        "en-US": "The local model configuration is unavailable. Unverified analysis is hidden.",
        "it-IT": "Configurazione del modello locale non disponibile. Le analisi non verificate sono nascoste.",
    },
    "analyst_disabled": {
        "zh-CN": "本地模型未配置，当前保留规则统计",
        "en-US": "No local model is configured. Rule-based statistics are still available.",
        "it-IT": "Nessun modello locale configurato. Le statistiche basate sulle regole restano disponibili.",
    },
    "analyst_busy": {
        "zh-CN": "本地经营分析仍在排队",
        "en-US": "Local business analysis is still queued.",
        "it-IT": "L’analisi aziendale locale è ancora in coda.",
    },
    "analyst_unavailable": {
        "zh-CN": "本地经营解读未通过证据校验或服务暂不可用；规则统计保留，未展示未经校验的结论",
        "en-US": "Local analysis failed verification or the service is temporarily unavailable. Rule-based statistics remain visible. Unverified conclusions are hidden.",
        "it-IT": "Verifica dell’analisi locale non riuscita o servizio temporaneamente non disponibile. Le statistiche basate sulle regole restano visibili. Le conclusioni non verificate sono nascoste.",
    },
    "incomplete": {
        "zh-CN": "AI 分析未完整生成，请重试。",
        "en-US": "The AI analysis was incomplete. Please try again.",
        "it-IT": "L’analisi AI è incompleta. Riprova.",
    },
    "kb_not_ready_short": {
        "zh-CN": "知识库服务未初始化",
        "en-US": "The knowledge base service is not initialized.",
        "it-IT": "Il servizio di banca dati non è inizializzato.",
    },
    "kb_not_ready": {
        "zh-CN": "抱歉，知识库服务暂不可用，请稍后重试。",
        "en-US": "Sorry, the knowledge base service is temporarily unavailable. Please try again later.",
        "it-IT": "Il servizio di banca dati non è al momento disponibile. Riprova più tardi.",
    },
    "kb_not_ready_retry": {
        "zh-CN": "知识库服务未初始化，请稍后重试",
        "en-US": "The knowledge base service is not initialized. Please try again later.",
        "it-IT": "Il servizio di banca dati non è inizializzato. Riprova più tardi.",
    },
    "kb_fallback": {
        "zh-CN": "抱歉，暂时无法回答您的问题。请查看操作手册对应章节。",
        "en-US": "Sorry, I cannot answer your question right now. Please check the relevant section of the operations manual.",
        "it-IT": "Al momento non è possibile rispondere alla domanda. Consulta la sezione corrispondente del manuale operativo.",
    },
    "kb_retrieval_unavailable": {
        "zh-CN": "AI 服务暂时不可用，以下是检索到的相关内容：",
        "en-US": "The AI service is temporarily unavailable. Here is the relevant content found:",
        "it-IT": "Il servizio AI è temporaneamente non disponibile. Ecco i contenuti pertinenti trovati:",
    },
    "kb_stream_interrupted": {
        "zh-CN": "回答生成中断，请重试",
        "en-US": "Answer generation was interrupted. Please try again.",
        "it-IT": "La generazione della risposta è stata interrotta. Riprova.",
    },
    "kb_generation_failed": {
        "zh-CN": "回答生成失败，请稍后重试",
        "en-US": "Failed to generate the answer. Please try again later.",
        "it-IT": "Impossibile generare la risposta. Riprova più tardi.",
    },
    "chat_truncated": {
        "zh-CN": "*(分析超过 25 秒已截断, 可重问获取完整回答)*",
        "en-US": "*(Analysis was truncated after 25 seconds. Ask again for a complete response.)*",
        "it-IT": "*(Analisi troncata dopo 25 secondi. Riformula la domanda per una risposta completa.)*",
    },
    "chat_cache_empty_fallback": {
        "zh-CN": "*(本次 AI 未生成答复，已显示 24 小时内对相同问题的历史回答。请重试。)*",
        "en-US": "*(AI did not generate a reply; showing a previous answer for the same question from the last 24 hours. Please try again.)*",
        "it-IT": "*(L’AI non ha generato una risposta; viene mostrata una risposta precedente delle ultime 24 ore per la stessa domanda. Riprova.)*",
    },
    "chat_cache_timeout_fallback": {
        "zh-CN": "*(本次 AI 思考超时, 已显示 24 小时内对相同问题的历史回答. 如需最新分析请稍后重试或换种问法.)*",
        "en-US": "*(AI timed out; showing a previous answer for the same question from the last 24 hours. Please try again later or rephrase for an updated analysis.)*",
        "it-IT": "*(L’AI ha superato il tempo limite; viene mostrata una risposta precedente delle ultime 24 ore per la stessa domanda. Riprova più tardi o riformula per un’analisi aggiornata.)*",
    },
    "analysis_failed": {
        "zh-CN": "分析生成失败，请稍后重试",
        "en-US": "Analysis generation failed. Please try again later.",
        "it-IT": "Generazione dell’analisi non riuscita. Riprova più tardi.",
    },
}


def failure_text(key, locale=None):
    messages = MESSAGES[key]
    return messages.get(locale or _language.get(), messages[DEFAULT_LANGUAGE])
