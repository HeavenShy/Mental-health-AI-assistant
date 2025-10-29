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
