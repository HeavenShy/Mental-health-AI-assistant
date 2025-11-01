from google import genai
from google.genai import types
from django.conf import settings
import json
import logging
from django.core.mail import send_mail

logger = logging.getLogger(__name__)

Gemini_api_key = 'AIzaSyBJFFoPrvGMvCvw-G2kj6507W5gzpZ6MWU'
client = genai.Client(api_key=Gemini_api_key)

def ask_AI(message):
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=message,
        config=types.GenerateContentConfig(
            system_instruction="You are a psychological counselor. You need to understand the psychological state of the clients and help them solve their psychological problems.")
    )
    answer = response.text
    return answer


def analyze_conversations(chats):
    # Prepare the conversation history for analysis
    conversation_history = ""
    for chat in chats:
        conversation_history += f"User: {chat.message}\nAI: {chat.response}\n\n"

    # Prompt for the AI to analyze the conversations
    analysis_prompt = f"""
    Based on the following conversation between a user and a mental health AI assistant, 
    provide a comprehensive psychological analysis of the user's mental state.

    CONVERSATION:
    {conversation_history}

    Analyze the user's mental state and provide:
    1. A detailed analysis of their psychological situation (about 4-5 paragraphs)
    2. Assess if the user is at high risk (for self-harm, severe depression, etc.) or low risk
    3. A brief explanation for the risk assessment

    Format your response as follows:
    ANALYSIS: [detailed analysis here]
    RISK: [high/low]
    RISK_EXPLANATION: [brief explanation here]
    """

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=analysis_prompt
    )

    result = response.text

    # Parse the response to extract the sections
    analysis_section = ""
    risk_level = "low"  # Default to low risk
    risk_explanation = ""

    if "ANALYSIS:" in result and "RISK:" in result:
        sections = result.split("RISK:")
        analysis_section = sections[0].replace("ANALYSIS:", "").strip()

        risk_parts = sections[1].split("RISK_EXPLANATION:")
        risk_level = risk_parts[0].strip().lower()

        # Validate risk level (only accept 'high' or 'low')
        if risk_level not in ['high', 'low']:
            risk_level = 'low'  # Default to low if invalid

        if len(risk_parts) > 1:
            risk_explanation = risk_parts[1].strip()

    return {
        "analysis": analysis_section,
        "risk": risk_level,
        "risk_explanation": risk_explanation
    }

def notify_institution(user, risk: str, reason: str):
    """
    将高风险事件通知机构（邮件）。需要在 settings 配置邮件。
    """
    payload = {
        "username": user.username,
        "email": user.email,
        "risk": risk,
        "reason": reason,
    }
    subject = f"[ALERT] High Risk User: {user.username}"
    body = json.dumps(payload, ensure_ascii=False, indent=2)

    try:
        send_mail(
            subject,
            body,
            settings.DEFAULT_FROM_EMAIL,                          # 发件人
            [getattr(settings, "INSTITUTION_EMAIL", "yhcai1005@outlook.com")],  # 机构邮箱
            fail_silently=False,
        )
        logger.info("Email alert sent to institution")
    except Exception as e:
        logger.exception("Email alert failed: %s", e)