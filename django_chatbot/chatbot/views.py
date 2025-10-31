from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse
from django.db.models import Avg
from google import genai
from google.genai import types
from .models import Chat, Evaluation, OrderIntent
from .services.flow import (
    want_to_buy_drug, is_valid_phone, is_valid_address,
    normalize_pay, generate_order_no, send_order_email, pay_display, PAY_HINT
)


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
    4. A numeric SCORE between 0 and 100 indicating emotional well-being (higher is better)

    Format your response as follows:
    ANALYSIS: [detailed analysis here]
    RISK: [high/low]
    RISK_EXPLANATION: [brief explanation here]
    SCORE: [0-100 integer]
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
    score_value = None

    if "ANALYSIS:" in result and "RISK:" in result:
        sections = result.split("RISK:")
        analysis_section = sections[0].replace("ANALYSIS:", "").strip()

        risk_parts = sections[1].split("RISK_EXPLANATION:")
        risk_level = risk_parts[0].strip().lower()

        # Validate risk level (only accept 'high' or 'low')
        if risk_level not in ['high', 'low']:
            risk_level = 'low'  # Default to low if invalid

        if len(risk_parts) > 1:
            score_parts = risk_parts[1].split("SCORE:")
            risk_explanation = score_parts[0].strip()
            if len(score_parts) > 1:
                try:
                    score_candidate = score_parts[1].strip()
                    # keep only digits at start
                    score_digits = "".join(
                        ch for ch in score_candidate if ch.isdigit())
                    if score_digits:
                        score_value = int(score_digits)
                        score_value = max(0, min(100, score_value))
                except Exception:
                    score_value = None

    return {
        "analysis": analysis_section,
        "risk": risk_level,
        "risk_explanation": risk_explanation,
        "score": score_value
    }


# Create your views here.
# @login_required
# def chatbot(request):
#     chats = Chat.objects.filter(
#         user=request.user) if request.user.is_authenticated else []
#
#     if request.method == 'POST':
#         message = request.POST.get('message')
#         response = ask_AI(message)
#
#         if request.user.is_authenticated:
#             chat = Chat(user=request.user, message=message,
#                         response=response, created_at=timezone.now())
#             chat.save()
#
#         return JsonResponse({'message': message, 'response': response})
#     return render(request, 'chatbot.html', {'chats': chats})

@login_required
def chatbot(request):
    chats = Chat.objects.filter(user=request.user).order_by("created_at")



    if request.method == 'POST':
        message = (request.POST.get('message') or "").strip()

        cancel_keywords = ("cancel", "stop order")

        if any(k in message.lower() for k in cancel_keywords):
            intent = OrderIntent.objects.filter(user=request.user).order_by("-updated_at").first()
            if intent and intent.step not in ("done", "cancel"):
                # save the intent record
                intent.step = "cancel"
                intent.save()
                reply = "Your ordering process has been cancelled. If you’d like to start again, just say 'I want to buy medicine'."

            else:
                reply = "There’s no active order to cancel."
            return JsonResponse({'message': message, 'response': reply})

        # --- Step 1: Get or create current order intent ---
        intent = OrderIntent.objects.filter(user=request.user).order_by("-updated_at").first()
        if not intent or intent.step in ("done", "cancel"):
            if want_to_buy_drug(message):
                intent = OrderIntent.objects.create(user=request.user, step="need_drug")
                reply = "Sure, I can help you create a medicine order. Please tell me the *drug name* first."
                return JsonResponse({'message': message, 'response': reply})
        else:
            # --- Step 2: Continue active order flow ---
            if intent.step == "need_drug":
                if not message:
                    reply = "Please tell me the drug name so I can proceed."
                    return JsonResponse({'message': message, 'response': reply})
                intent.drug_name = message
                intent.step = "need_address"
                intent.save()
                reply = "Got it. Please provide your *shipping address* (include city, street, and house number)."
                return JsonResponse({'message': message, 'response': reply})

            if intent.step == "need_address":
                if not is_valid_address(message):
                    reply = "That address seems incomplete. Please provide a more detailed address."
                    return JsonResponse({'message': message, 'response': reply})
                intent.address = message
                intent.step = "need_pay"
                intent.save()
                reply = f"Thanks. Please choose a *payment method*. {PAY_HINT}"
                return JsonResponse({'message': message, 'response': reply})

            if intent.step == "need_pay":
                code = normalize_pay(message)
                if not code:
                    reply = f"I couldn't recognize the payment method. {PAY_HINT}"
                    return JsonResponse({'message': message, 'response': reply})
                intent.pay_method = code
                intent.step = "need_phone"
                intent.save()
                reply = "Almost done! Please provide your *phone number* for delivery contact."
                return JsonResponse({'message': message, 'response': reply})

            if intent.step == "need_phone":
                if not is_valid_phone(message):
                    reply = "That phone number format doesn’t look valid. Please re-enter a correct phone number."
                    return JsonResponse({'message': message, 'response': reply})
                intent.phone = message
                intent.step = "confirm"
                intent.save()
                summary = (
                    f"Please confirm your order details:\n"
                    f"- Drug name: {intent.drug_name}\n"
                    f"- Address: {intent.address}\n"
                    f"- Payment: {pay_display(intent.pay_method)}\n"
                    f"- Phone: {intent.phone}\n\n"
                    "If everything is correct, reply **confirm**.\n"
                    "If you need to change something, say e.g. 'change address: <new address>'."
                )
                return JsonResponse({'message': message, 'response': summary})

            if intent.step == "confirm":
                low = message.lower()
                if "confirm" in low or "yes" in low or "ok" in low:
                    intent.order_no = generate_order_no()
                    intent.step = "done"
                    intent.save()

                    to_email = request.user.email or ""
                    if to_email:
                        try:
                            send_order_email(
                                to_email, intent.order_no,
                                intent.drug_name, intent.address,
                                intent.pay_method, intent.phone
                            )
                            mail_tip = f"The order details have been sent to your email: {to_email}"
                        except Exception:
                            mail_tip = "Email sending failed. Please check email settings."
                    else:
                        mail_tip = "Your account has no email bound, so the confirmation email could not be sent."

                    reply = (
                        f"✅ order created: {intent.order_no}\n"
                        f"Drug: {intent.drug_name}\n"
                        f"Address: {intent.address}\n"
                        f"Payment: {pay_display(intent.pay_method)}\n"
                        f"Phone: {intent.phone}\n\n"
                        f"{mail_tip}\n\n"
                        "Thank you for using our medication ordering service. Please use medication as directed by your doctor."
                    )
                    return JsonResponse({'message': message, 'response': reply})

                # Handle edits
                if message.lower().startswith("change address"):
                    new_addr = message.split(":", 1)[-1].strip()
                    if is_valid_address(new_addr):
                        intent.address = new_addr
                        intent.save()
                        return JsonResponse({'message': message, 'response': "Address updated. Please reply **confirm** if everything looks good."})
                    else:
                        return JsonResponse({'message': message, 'response': "That address still seems incomplete. Please provide a full address."})

                if message.lower().startswith("change drug"):
                    new_drug = message.split(":", 1)[-1].strip()
                    if new_drug:
                        intent.drug_name = new_drug
                        intent.save()
                        return JsonResponse({'message': message, 'response': "Drug name updated. Please reply **confirm** if correct."})
                    else:
                        return JsonResponse({'message': message, 'response': "Please specify the new drug name after 'change drug:'."})

                if message.lower().startswith("change pay"):
                    code = normalize_pay(message)
                    if code:
                        intent.pay_method = code
                        intent.save()
                        return JsonResponse({'message': message, 'response': f"Payment method updated to {pay_display(code)}. Please reply **confirm**."})
                    else:
                        return JsonResponse({'message': message, 'response': f"Unrecognized payment method. {PAY_HINT}"})

                if message.lower().startswith("change phone"):
                    new_phone = message.split(":", 1)[-1].strip()
                    if is_valid_phone(new_phone):
                        intent.phone = new_phone
                        intent.save()
                        return JsonResponse({'message': message, 'response': "Phone number updated. Please reply **confirm** if correct."})
                    else:
                        return JsonResponse({'message': message, 'response': "That phone number format is invalid. Please re-enter it."})

                return JsonResponse({'message': message, 'response': "Please reply **confirm** if the details are correct, or use 'change address/drug/pay/phone' to modify."})

        # --- Step 3: Normal AI chat ---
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
    chats = Chat.objects.filter(user=request.user).order_by(
        '-created_at')[:20]  # Get the most recent 20 chats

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
        score=analysis_result.get('score'),
        created_at=timezone.now()
    )
    evaluation.save()

    # Redirect to the evaluation page
    return render(request, 'evaluation.html', {'evaluation': evaluation})


@login_required
def evaluation_history(request):
    # Get all evaluations for the current user
    evaluations = Evaluation.objects.filter(
        user=request.user).order_by('-created_at')
    return render(request, 'evaluation_history.html', {'evaluations': evaluations})


@login_required
def view_evaluation(request, evaluation_id):
    # Get the specific evaluation
    evaluation = get_object_or_404(
        Evaluation, id=evaluation_id, user=request.user)
    return render(request, 'view_evaluation.html', {'evaluation': evaluation})


@login_required
def evaluation_trend(request):
    return render(request, 'evaluation_trend.html')


@login_required
def evaluation_trend_data(request):
    # Last 7 days including today
    end = timezone.now().date()
    start = end - timezone.timedelta(days=6)
    qs = (Evaluation.objects
          .filter(user=request.user, created_at__date__range=(start, end), score__isnull=False)
          .values('created_at__date')
          .annotate(avg_score=Avg('score'))
          .order_by('created_at__date'))

    # Ensure all days are present
    day_to_score = {item['created_at__date']: round(
        item['avg_score'], 2) for item in qs}
    labels = []
    data = []
    for i in range(7):
        day = start + timezone.timedelta(days=i)
        labels.append(day.strftime('%m-%d'))
        data.append(day_to_score.get(day, None))

    return JsonResponse({
        'labels': labels,
        'data': data,
    })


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
