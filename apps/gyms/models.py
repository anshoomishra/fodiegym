from django.conf import settings
from django.contrib.gis.db import models as gis_models
from django.db import models


class Gym(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending approval"
        ACTIVE = "active", "Active"
        REJECTED = "rejected", "Rejected"
        SUSPENDED = "suspended", "Suspended"

    name = models.CharField(max_length=160)
    slug = models.SlugField(max_length=180, unique=True)
    description = models.TextField(blank=True)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=100, db_index=True)
    state = models.CharField(max_length=100)
    postal_code = models.CharField(max_length=12, blank=True)
    location = gis_models.PointField(
        srid=4326,
        geography=True,
        null=True,
        blank=True,
    )
    starting_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
    )
    currency = models.CharField(max_length=3, default="INR")
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=32, blank=True)
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_gyms",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)
        indexes = [
            models.Index(fields=("status", "city"), name="gym_status_city_idx"),
        ]

    def __str__(self):
        return self.name


class GymMembership(models.Model):
    class Role(models.TextChoices):
        OWNER = "owner", "Owner"
        TRAINER = "trainer", "Trainer"
        MEMBER = "member", "Member"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        INVITED = "invited", "Invited"
        SUSPENDED = "suspended", "Suspended"

    gym = models.ForeignKey(
        Gym,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="gym_memberships",
    )
    role = models.CharField(max_length=12, choices=Role.choices)
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("gym", "user"),
                name="unique_user_gym_membership",
            ),
        ]

    def __str__(self):
        return f"{self.user} - {self.gym} ({self.role})"


class GymFacility(models.Model):
    gym = models.ForeignKey(Gym, on_delete=models.CASCADE, related_name="facilities")
    name = models.CharField(max_length=100)

    class Meta:
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(
                fields=("gym", "name"),
                name="unique_gym_facility_name",
            ),
        ]

    def __str__(self):
        return self.name


class GymService(models.Model):
    gym = models.ForeignKey(Gym, on_delete=models.CASCADE, related_name="services")
    name = models.CharField(max_length=100)

    class Meta:
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(
                fields=("gym", "name"),
                name="unique_gym_service_name",
            ),
        ]

    def __str__(self):
        return self.name


class GymReview(models.Model):
    gym = models.ForeignKey(Gym, on_delete=models.CASCADE, related_name="reviews")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="gym_reviews",
    )
    rating = models.PositiveSmallIntegerField()
    body = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("gym", "user"),
                name="unique_user_gym_review",
            ),
            models.CheckConstraint(
                condition=models.Q(rating__gte=1, rating__lte=5),
                name="gym_review_rating_1_to_5",
            ),
        ]

    def __str__(self):
        return f"{self.gym}: {self.rating}/5"
