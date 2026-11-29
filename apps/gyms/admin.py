from django.contrib import admin

from .models import Gym, GymFacility, GymMembership, GymReview, GymService


class GymFacilityInline(admin.TabularInline):
    model = GymFacility
    extra = 0


class GymServiceInline(admin.TabularInline):
    model = GymService
    extra = 0


@admin.register(Gym)
class GymAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "status", "created_by", "created_at")
    list_filter = ("status", "city", "state")
    list_editable = ("status",)
    search_fields = (
        "name",
        "city",
        "state",
        "address",
        "created_by__email",
        "contact_email",
        "contact_phone",
    )
    date_hierarchy = "created_at"
    list_select_related = ("created_by",)
    raw_id_fields = ("created_by",)
    readonly_fields = ("created_at", "updated_at")
    list_per_page = 50
    prepopulated_fields = {"slug": ("name",)}
    inlines = (GymFacilityInline, GymServiceInline)

    fieldsets = (
        (
            "Gym details",
            {
                "fields": (
                    "name",
                    "slug",
                    "description",
                    "status",
                    "created_by",
                )
            },
        ),
        (
            "Location",
            {
                "fields": (
                    "address",
                    "city",
                    "state",
                    "postal_code",
                    "location",
                )
            },
        ),
        (
            "Pricing and contact",
            {
                "fields": (
                    "starting_price",
                    "currency",
                    "contact_email",
                    "contact_phone",
                )
            },
        ),
        ("Timestamps", {"fields": ("created_at", "updated_at")}),
    )


@admin.register(GymMembership)
class GymMembershipAdmin(admin.ModelAdmin):
    list_display = ("gym", "user", "role", "status", "created_at")
    list_filter = ("role", "status", "gym__city")
    list_editable = ("role", "status")
    search_fields = ("gym__name", "gym__city", "user__email")
    list_select_related = ("gym", "user")
    raw_id_fields = ("gym", "user")
    readonly_fields = ("created_at",)
    date_hierarchy = "created_at"
    list_per_page = 50


@admin.register(GymReview)
class GymReviewAdmin(admin.ModelAdmin):
    list_display = ("gym", "user", "rating", "created_at")
    list_filter = ("rating",)
    search_fields = ("gym__name", "gym__city", "user__email", "body")
    list_select_related = ("gym", "user")
    raw_id_fields = ("gym", "user")
    readonly_fields = ("created_at",)
    date_hierarchy = "created_at"
    list_per_page = 50


@admin.register(GymFacility)
class GymFacilityAdmin(admin.ModelAdmin):
    list_display = ("name", "gym", "gym_city")
    list_filter = ("gym__city", "gym__status")
    search_fields = ("name", "gym__name", "gym__city")
    list_select_related = ("gym",)
    raw_id_fields = ("gym",)
    list_per_page = 50

    @admin.display(description="City", ordering="gym__city")
    def gym_city(self, obj):
        return obj.gym.city


@admin.register(GymService)
class GymServiceAdmin(admin.ModelAdmin):
    list_display = ("name", "gym", "gym_city")
    list_filter = ("gym__city", "gym__status")
    search_fields = ("name", "gym__name", "gym__city")
    list_select_related = ("gym",)
    raw_id_fields = ("gym",)
    list_per_page = 50

    @admin.display(description="City", ordering="gym__city")
    def gym_city(self, obj):
        return obj.gym.city
