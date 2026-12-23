"""Tables of migration 014. Balances and ledger rows are written by database triggers."""
from django.conf import settings
from django.db import models


class Wallet(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, primary_key=True,
        on_delete=models.DO_NOTHING, related_name="wallet",
    )
    balance = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    class Meta:
        managed = False
        db_table = "wallets"


class Transaction(models.Model):
    class Kind(models.TextChoices):
        DEPOSIT = "deposit", "شارژ کیف پول"
        WITHDRAW = "withdraw", "برداشت"
        HOLD = "hold", "بلوکه‌شدن برای قرارداد"
        RELEASE = "release", "دریافت دستمزد"
        REFUND = "refund", "بازگشت مبلغ امانت"

    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.DO_NOTHING,
        related_name="wallet_transactions",
    )
    kind = models.CharField(max_length=10, choices=Kind.choices)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    balance_after = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    contract = models.ForeignKey(
        "proposals.Contract", null=True, blank=True,
        on_delete=models.DO_NOTHING, related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        managed = False
        db_table = "wallet_transactions"
        ordering = ["-id"]


class Escrow(models.Model):
    """The money of one contract, kept aside until the project is finished."""

    class Status(models.TextChoices):
        HELD = "held", "در امانت"
        RELEASED = "released", "پرداخت‌شده به فریلنسر"
        REFUNDED = "refunded", "برگشت‌خورده به کارفرما"

    id = models.BigAutoField(primary_key=True)
    contract = models.OneToOneField(
        "proposals.Contract", on_delete=models.DO_NOTHING, related_name="escrow"
    )
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    released_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.HELD)
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        managed = False
        db_table = "escrows"

    @property
    def remaining(self):
        return self.amount - self.released_amount
