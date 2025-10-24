from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse
from google import genai
from google.genai import types

from django.contrib import auth
from django.contrib.auth.models import User
from django.contrib.auth.decorators import login_required
from .models import Chat, Evaluation

from django.utils import timezone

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


# Create your views here.
@login_required
def chatbot(request):
    chats = Chat.objects.filter(user=request.user) if request.user.is_authenticated else []

    if request.method == 'POST':
        message = request.POST.get('message')
        response = ask_AI(message)

        if request.user.is_authenticated:
            chat = Chat(user=request.user, message=message, response=response, created_at=timezone.now())
            chat.save()

        return JsonResponse({'message': message, 'response': response})
    return render(request, 'chatbot.html', {'chats': chats})


@login_required
def evaluate(request):
    # Get the user's chat history
    chats = Chat.objects.filter(user=request.user).order_by('-created_at')[:20]  # Get the most recent 20 chats

    if not chats:
        # If no chats found, redirect back with a message
        # In a real app, you'd use Django messages for this
        return render(request, 'chatbot.html', {'error_message': 'No conversation history found to evaluate.'})

    # Analyze the conversations
    analysis_result = analyze_conversations(chats)

    # Create a new evaluation record
    evaluation = Evaluation(
        user=request.user,
        analysis=analysis_result['analysis'],
        risk=analysis_result['risk'],
        risk_explanation=analysis_result['risk_explanation'],
        created_at=timezone.now()
    )
    evaluation.save()

    # Redirect to the evaluation page
    return render(request, 'evaluation.html', {'evaluation': evaluation})


@login_required
def evaluation_history(request):
    # Get all evaluations for the current user
    evaluations = Evaluation.objects.filter(user=request.user).order_by('-created_at')
    return render(request, 'evaluation_history.html', {'evaluations': evaluations})


@login_required
def view_evaluation(request, evaluation_id):
    # Get the specific evaluation
    evaluation = get_object_or_404(Evaluation, id=evaluation_id, user=request.user)
    return render(request, 'view_evaluation.html', {'evaluation': evaluation})


def login(request):
    # If user is already authenticated, redirect to chatbot
    if request.user.is_authenticated:
        return redirect('chatbot')

    if request.method == 'POST':
        username = request.POST['username']
        password = request.POST['password']
        user = auth.authenticate(request, username=username, password=password)
        if user is not None:
            auth.login(request, user)
            return redirect('chatbot')
        else:
            error_message = 'Invalid username or password'
            return render(request, 'login.html', {'error_message': error_message})
    else:
        return render(request, 'login.html')


def register(request):
    # If user is already authenticated, redirect to chatbot
    if request.user.is_authenticated:
        return redirect('chatbot')

    if request.method == 'POST':
        username = request.POST['username']
        email = request.POST['email']
        password1 = request.POST['password1']
        password2 = request.POST['password2']

        if password1 == password2:
            try:
                user = User.objects.create_user(username, email, password1)
                user.save()
                auth.login(request, user)
                return redirect('chatbot')
            except:
                error_message = 'Error creating account'
                return render(request, 'register.html', {'error_message': error_message})
        else:
            error_message = 'Password dont match'
            return render(request, 'register.html', {'error_message': error_message})
    return render(request, 'register.html')


def logout(request):
    auth.logout(request)
    return redirect('login')