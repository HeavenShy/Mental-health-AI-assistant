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
    4. A mood score from 0 to 100, where:
       - 0-40: Poor mental health, needs immediate attention
       - 41-70: Moderate mental health
       - 71-100: Good mental health

    Format your response as follows:
    ANALYSIS: [detailed analysis here]
    RISK: [high/low]
    RISK_EXPLANATION: [brief explanation here]
    SCORE: [integer from 0 to 100]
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
    score = None

    if "ANALYSIS:" in result and "RISK:" in result:
        sections = result.split("RISK:")
        analysis_section = sections[0].replace("ANALYSIS:", "").strip()

        if len(sections) > 1:
            risk_parts = sections[1].split("RISK_EXPLANATION:")
            risk_level = risk_parts[0].strip().lower()

            # Validate risk level (only accept 'high' or 'low')
            if risk_level not in ['high', 'low']:
                risk_level = 'low'  # Default to low if invalid

            if len(risk_parts) > 1:
                score_parts = risk_parts[1].split("SCORE:")
                risk_explanation = score_parts[0].strip()

                # Extract score if present
                if len(score_parts) > 1:
                    try:
                        score_str = score_parts[1].strip().split()[0]  # Get first number
                        score = int(score_str)
                        # Clamp score between 0 and 100
                        score = max(0, min(100, score))
                    except (ValueError, IndexError):
                        # If score parsing fails, calculate based on risk
                        score = 30 if risk_level == 'high' else 70

    # If score still not set, calculate based on risk level
    if score is None:
        score = 30 if risk_level == 'high' else 70

    return {
        "analysis": analysis_section,
        "risk": risk_level,
        "risk_explanation": risk_explanation,
        "score": score
    }

def notify_institution(user, risk: str, reason: str):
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
            settings.DEFAULT_FROM_EMAIL,
            [getattr(settings, "INSTITUTION_EMAIL", "yhcai1005@outlook.com")],
            fail_silently=False,
        )
        logger.info("Email alert sent to institution")
    except Exception as e:
        logger.exception("Email alert failed: %s", e)