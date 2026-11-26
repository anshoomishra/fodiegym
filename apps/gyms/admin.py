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
    list_filter = ("status", "city")
    search_fields = ("name", "city", "address")
    prepopulated_fields = {"slug": ("name",)}
    inlines = (GymFacilityInline, GymServiceInline)


@admin.register(GymMembership)
class GymMembershipAdmin(admin.ModelAdmin):
    list_display = ("gym", "user", "role", "status", "created_at")
    list_filter = ("role", "status")
    search_fields = ("gym__name", "user__email")


@admin.register(GymReview)
class GymReviewAdmin(admin.ModelAdmin):
    list_display = ("gym", "user", "rating", "created_at")
    list_filter = ("rating",)
    search_fields = ("gym__name", "user__email")
