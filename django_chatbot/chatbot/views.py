from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse
from django.contrib import messages
from django.views.decorators.http import require_POST
from django.utils.dateparse import parse_datetime
from django.db.models import Avg
from google import genai
from google.genai import types
from .models import Chat, Evaluation, OrderIntent, Appointment
from .services.flow import (
    want_to_buy_drug, is_valid_phone, is_valid_address,
    normalize_pay, generate_order_no, send_order_email, pay_display, PAY_HINT
)


from django.contrib import auth
from django.contrib.auth.models import User
from django.contrib.auth.decorators import login_required
from .models import Chat, Evaluation

from django.utils import timezone

from .auto_tasks import run_evaluation_for_user
from .service import ask_AI
from .service import analyze_conversations
from .service import notify_institution
from .auto_tasks import trigger_auto_eval
from django.core.mail import send_mail
from django.conf import settings

Gemini_api_key = 'AIzaSyBJFFoPrvGMvCvw-G2kj6507W5gzpZ6MWU'
client = genai.Client(api_key=Gemini_api_key)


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

                # 记录“发起评估”的时间，用于只查询这条消息之后产生的评估
                since = timezone.now()

                result = trigger_auto_eval(request.user) or {}
                risk = (result.get('risk') or '').lower()

                # 情况A：同步/即时得到了高风险 → 立刻让前端弹窗
                if risk == 'high':
                    return JsonResponse({
                        'message': message,
                        'response': response,
                        'show_high_risk': True,  # <- 前端用这个键判断是否立刻弹窗
                        'evaluation_id': result.get('evaluation_id'),
                        'risk': 'high',
                    })

                # 情况B：异步尚未完成 → 告诉前端：稍后轮询
                return JsonResponse({
                    'message': message,
                    'response': response,
                    'eval_pending': True,  # <- 前端据此开启轮询
                    'since': since.isoformat(),  # ISO 时间戳，后端据此过滤“之后”的评估
                })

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

    show_modal = False
    if evaluation.risk == 'high':
        show_modal = True
        try:
            notify_institution(request.user, evaluation.risk, evaluation.risk_explanation)
            messages.info(request, "High risk detected. We have notified the institution.")
        except Exception as e:
            messages.warning(request, f"Failed to notify institution: {e}")

    return render(request, 'evaluation.html', {
        'evaluation': evaluation,
        'show_high_risk_modal': show_modal,  # 模板用这个条件显示弹窗
    })

@require_POST
@login_required
def book_appointment(request):
    """
    接收前端弹窗提交：预约时间 + 给医生的说明
    依赖 models.Appointment
    """
    dt_str = (request.POST.get("preferred_time") or "").strip()  # <input type="datetime-local">
    reason = (request.POST.get("reason") or "").strip()
    risk   = (request.POST.get("risk") or "high").strip().lower()

    # 解析用户选择的时间（支持 2025-11-01T14:30 这种格式）
    preferred = parse_datetime(dt_str)
    if not preferred:
        messages.error(request, "Invalid datetime format.")
        return redirect("evaluation_history")
    if timezone.is_naive(preferred):
        preferred = timezone.make_aware(preferred, timezone.get_current_timezone())

    appt = Appointment.objects.create(
        user=request.user,
        risk_level=risk,
        reason=reason,
        preferred_time=preferred,
        status="requested",
    )

    if getattr(settings, "EMAIL_BACKEND", "").endswith("console.EmailBackend"):
        to_addr = request.user.email or "test@example.com"
        subject = "[MH Assistant] New appointment request"
        if timezone.is_aware(preferred):
            pref_str = timezone.localtime(preferred).strftime("%Y-%m-%d %H:%M")
        else:
            pref_str = preferred.strftime("%Y-%m-%d %H:%M")

        body = (
            f"User: {request.user.username}\n"
            f"Risk: {risk}\n"
            f"Preferred: {pref_str}\n"
            f"Reason: {reason}\n"
            f"Appointment ID: {appt.id}\n"
        )
        try:
            send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [to_addr], fail_silently=False)
            messages.info(request, "A confirmation email has been printed to the Django console.")
        except Exception as e:
            messages.warning(request, f"Email send failed: {e}")

    messages.success(request, "Appointment request submitted.")
    return redirect("appointments")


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

@login_required
def eval_status_since(request):
    since_str = request.GET.get('since', '')
    dt = parse_datetime(since_str) if since_str else None

    if dt and timezone.is_naive(dt):
        dt = timezone.make_aware(dt, timezone.get_current_timezone())

    qs = Evaluation.objects.filter(user=request.user)
    if dt:
        qs = qs.filter(created_at__gte=dt)

    last = qs.order_by('-created_at').first()
    if not last:
        return JsonResponse({'ready': False})

    return JsonResponse({
        'ready': True,
        'risk': last.risk,
        'evaluation_id': last.id,
    })

@login_required
def appointments_list(request):
    qs = (Appointment.objects
          .filter(user=request.user)
          .order_by('-created_at'))  # 或按 preferred_time 排
    return render(request, 'appointments.html', {'appointments': qs})

@login_required
def cancel_appointment(request, pk):
    appt = get_object_or_404(Appointment, id=pk, user=request.user)
    if request.method == 'POST':
        if appt.status not in ('cancelled', 'completed'):
            appt.status = 'cancelled'
            appt.save()
            messages.success(request, 'Your appointment has been cancelled.')
        else:
            messages.info(request, 'This appointment cannot be cancelled.')
        return redirect('appointments')
    # GET 也直接回列表（或做确认页）
    return redirect('appointments')