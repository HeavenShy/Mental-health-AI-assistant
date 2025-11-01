from django.db import models
from django.contrib.auth.models import User

# Create your models here.


class Chat(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    message = models.TextField()
    response = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.user.username}: {self.message}'


class Evaluation(models.Model):
    RISK_CHOICES = [
        ('low', 'Low'),
        ('high', 'High'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE)
    analysis = models.TextField()
    risk = models.CharField(max_length=4, choices=RISK_CHOICES, default='low')
    risk_explanation = models.TextField()
    score = models.PositiveSmallIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'Evaluation for {self.user.username} - {self.created_at}'

    class Meta:
        ordering = ['-created_at']


class OrderIntent(models.Model):
    STEP_CHOICES = [
        ('idle', 'Idle'),
        ('need_drug', 'Need drug name'),
        ('need_address', 'Need address'),
        ('need_pay', 'Need payment method'),
        ('need_phone', 'Need phone number'),
        ('confirm', 'Confirming'),
        ('done', 'Completed'),
        ('cancel', 'Cancelled'),
    ]
    PAY_CHOICES = [
        ('card', 'Bank card'),
        ('cod', 'Cash on delivery'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='order_intents')
    step = models.CharField(max_length=20, choices=STEP_CHOICES, default='idle')
    drug_name = models.CharField(max_length=200, blank=True, default='')
    address = models.TextField(blank=True, default='')
    pay_method = models.CharField(max_length=20, blank=True, default='')
    phone = models.CharField(max_length=30, blank=True, default='')
    order_no = models.CharField(max_length=40, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def is_complete(self):
        return all([self.drug_name, self.address, self.pay_method, self.phone])

    def __str__(self):
        return f"OrderIntent<{self.user.username}:{self.step}:{self.order_no or 'N/A'}>"


class Appointment(models.Model):
    STATUS_CHOICES = [
        ('requested', 'Requested'),
        ('confirmed', 'Confirmed'),
        ('cancelled', 'Cancelled'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='appointments')
    risk_level = models.CharField(max_length=10, choices=Evaluation.RISK_CHOICES)
    reason = models.TextField(blank=True, default='')
    preferred_time = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default='requested')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', 'created_at']),
        ]

    def __str__(self):
        when = self.preferred_time.isoformat() if self.preferred_time else 'TBD'
        return f"Appointment<{self.user.username}:{self.risk_level}:{when}:{self.status}>"