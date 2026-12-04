"""Jeux de règles fiscales et sociales par pays : données GLOBALES (hors tenant), versionnées et datées.

Règle impérative (CLAUDE.md) : on n'invente jamais une valeur légale. Le code l'applique :
- `validated` exige une source, un relecteur et une date de relecture ;
- un jeu `is_fictional` ne peut JAMAIS être `validated` (il ne sert qu'aux simulations et aux tests) ;
- un jeu `validated` est immuable : toute correction = nouvelle version.
"""
from django.conf import settings
from django.db import models


class ImmutableRuleSet(Exception):
    """Tentative de modifier un jeu de règles validé ou déprécié."""


class RuleSet(models.Model):
    STATUS = [(s, s) for s in ("draft", "sourced", "validated", "deprecated")]
    PAYROLL_STATUS = [(s, s) for s in ("unavailable", "draft", "validated")]
    ROUNDING_MODES = [(s, s) for s in ("half_up", "half_even", "down", "up")]
    ROUNDING_SCOPES = [(s, s) for s in ("line", "total")]

    country_code = models.CharField(max_length=2, db_index=True)
    version = models.PositiveIntegerField()
    valid_from = models.DateField()
    valid_to = models.DateField(null=True, blank=True)
    currency_code = models.CharField(max_length=3)
    status = models.CharField(max_length=20, choices=STATUS, default="draft")
    payroll_status = models.CharField(max_length=20, choices=PAYROLL_STATUS, default="unavailable")
    source_url = models.CharField(max_length=500, null=True, blank=True)
    rounding_mode = models.CharField(max_length=10, choices=ROUNDING_MODES, default="half_up")
    rounding_scope = models.CharField(max_length=10, choices=ROUNDING_SCOPES, default="line")
    # Paramètres du moteur : currency_decimals, period_unit, tax_code, category_treatment, overtime_tiers,
    # max_deduction_ratio. Données sourcées comme le reste, jamais des valeurs par défaut du code.
    payroll_parameters = models.JSONField(default=dict)
    is_fictional = models.BooleanField(default=False)  # exemple FICTIF : simulation uniquement
    # Empreinte des règles au moment de la validation : toute altération ultérieure est détectée au calcul.
    rules_checksum = models.CharField(max_length=64, blank=True, default="")
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Champs figés dès que le jeu est validé (seuls status -> deprecated et valid_to restent modifiables).
    FROZEN_FIELDS = (
        "country_code", "version", "valid_from", "currency_code", "source_url", "rounding_mode", "rounding_scope",
        "payroll_parameters", "is_fictional", "rules_checksum", "reviewed_by_id", "reviewed_at",
    )

    class Meta:
        db_table = "rule_set"
        constraints = [
            models.UniqueConstraint(fields=["country_code", "version"], name="uq_rule_set_version"),
            models.UniqueConstraint(fields=["country_code", "valid_from"], name="uq_rule_set_from"),
            models.CheckConstraint(
                condition=models.Q(valid_to__isnull=True) | models.Q(valid_to__gte=models.F("valid_from")),
                name="ck_rule_set_dates",
            ),
            # « Ne jamais inventer » : pas de validation sans source ni relecteur.
            models.CheckConstraint(
                condition=~models.Q(status="validated")
                | (models.Q(source_url__isnull=False) & models.Q(reviewed_by__isnull=False) & models.Q(reviewed_at__isnull=False)),
                name="ck_rule_set_validated",
            ),
            models.CheckConstraint(
                condition=~models.Q(payroll_status="validated") | models.Q(status="validated"), name="ck_rule_set_payroll_valid"
            ),
            # Un exemple fictif ne devient jamais « validé », donc jamais utilisable en paie officielle.
            models.CheckConstraint(
                condition=~models.Q(is_fictional=True) | (~models.Q(status="validated") & ~models.Q(payroll_status="validated")),
                name="ck_rule_set_fictional_never_validated",
            ),
        ]

    def __str__(self):
        return f"{self.country_code}/v{self.version} ({self.status})"

    def save(self, *args, **kwargs):
        if self.pk:
            old = RuleSet.objects.filter(pk=self.pk).first()
            if old is not None and old.status in ("validated", "deprecated"):
                changed = [f for f in self.FROZEN_FIELDS if getattr(old, f) != getattr(self, f)]
                if changed or (old.status == "deprecated" and self.status != "deprecated"):
                    raise ImmutableRuleSet(f"Jeu de règles {old} figé : créer une nouvelle version ({changed or 'statut'}).")
        super().save(*args, **kwargs)


class _RuleChild(models.Model):
    """Enfants d'un jeu de règles : modifiables seulement tant que le jeu n'est ni validé ni déprécié."""

    class Meta:
        abstract = True

    def _guard(self):
        rule_set = RuleSet.objects.filter(pk=self.rule_set_id).only("status").first()
        if rule_set is not None and rule_set.status in ("validated", "deprecated"):
            raise ImmutableRuleSet("Jeu de règles figé : ses valeurs ne peuvent plus être modifiées ou supprimées.")

    def save(self, *args, **kwargs):
        self._guard()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        self._guard()
        return super().delete(*args, **kwargs)


class PayCeiling(_RuleChild):
    rule_set = models.ForeignKey(RuleSet, on_delete=models.CASCADE, related_name="ceilings")
    code = models.CharField(max_length=40)
    amount = models.DecimalField(max_digits=18, decimal_places=4)
    period_unit = models.CharField(max_length=10, default="month")
    source_ref = models.CharField(max_length=255, null=True, blank=True)

    class Meta:
        db_table = "pay_ceiling"
        constraints = [
            models.UniqueConstraint(fields=["rule_set", "code"], name="uq_ceiling_code"),
            models.CheckConstraint(condition=models.Q(amount__gte=0), name="ck_ceiling_amount"),
        ]


class Contribution(_RuleChild):
    PAYERS = [("employee", "employee"), ("employer", "employer")]

    rule_set = models.ForeignKey(RuleSet, on_delete=models.CASCADE, related_name="contributions")
    code = models.CharField(max_length=40)
    label = models.CharField(max_length=150)
    payer = models.CharField(max_length=10, choices=PAYERS)
    rate = models.DecimalField(max_digits=9, decimal_places=6)  # fraction : 0.010000 = 1 %
    base_code = models.CharField(max_length=40)
    ceiling_code = models.CharField(max_length=40, null=True, blank=True)
    deductible_from_tax = models.BooleanField(default=False)
    source_ref = models.CharField(max_length=255, null=True, blank=True)

    class Meta:
        db_table = "contribution"
        constraints = [
            models.UniqueConstraint(fields=["rule_set", "code", "payer"], name="uq_contribution"),
            models.CheckConstraint(condition=models.Q(rate__gte=0) & models.Q(rate__lte=1), name="ck_contribution_rate"),
        ]


class TaxBracket(_RuleChild):
    rule_set = models.ForeignKey(RuleSet, on_delete=models.CASCADE, related_name="brackets")
    tax_code = models.CharField(max_length=40)
    lower_bound = models.DecimalField(max_digits=18, decimal_places=4)
    upper_bound = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    rate = models.DecimalField(max_digits=9, decimal_places=6)
    fixed_amount = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    period_unit = models.CharField(max_length=10, default="month")
    source_ref = models.CharField(max_length=255, null=True, blank=True)

    class Meta:
        db_table = "tax_bracket"
        constraints = [
            models.UniqueConstraint(fields=["rule_set", "tax_code", "lower_bound"], name="uq_bracket"),
            models.CheckConstraint(
                condition=models.Q(upper_bound__isnull=True) | models.Q(upper_bound__gt=models.F("lower_bound")),
                name="ck_bracket_bounds",
            ),
            models.CheckConstraint(condition=models.Q(rate__gte=0) & models.Q(rate__lte=1), name="ck_bracket_rate"),
        ]
