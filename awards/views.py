from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.permissions import is_church_staff

from .boards import WEIGHT_NOTE, all_cards, span
from .forms import RecognitionForm
from .models import Recognition

MONTHS = ["Whole year", "January", "February", "March", "April", "May", "June",
          "July", "August", "September", "October", "November", "December"]


def _staff(request):
    if not is_church_staff(request.user):
        raise PermissionDenied


def _params(data):
    today = timezone.localdate()
    try:
        year, month = int(data.get("year", today.year)), int(data.get("month", today.month))
    except ValueError:
        year, month = today.year, today.month
    if not 2000 <= year <= 2100:
        year = today.year
    if month not in range(13):
        month = today.month
    return year, month


def _back(year, month):
    return redirect(f"{reverse('awards:board')}?year={year}&month={month}")


@login_required
def board(request):
    _staff(request)
    year, month = _params(request.GET)
    start, end = span(year, month)
    today = timezone.localdate()
    return render(request, "awards/board.html", {
        "year": year, "month": month, "months": list(enumerate(MONTHS)),
        "years": range(today.year, today.year - 6, -1),
        "label": f"{MONTHS[month]} {year}" if month else f"{year}",
        "cards": all_cards(request.user.church, start, end),
        "recognitions": Recognition.objects.filter(church=request.user.church, year=year),
        "form": RecognitionForm(),
    })


@require_POST
@login_required
def add(request):
    _staff(request)
    year, month = _params(request.POST)
    form = RecognitionForm(request.POST)
    if form.is_valid():
        r = form.save(commit=False)
        r.church, r.year, r.created_by = request.user.church, year, request.user
        r.save()
        messages.success(request, "Recognition added.")
    else:
        messages.error(request, "Choose an award and enter the recipient's name.")
    return _back(year, month)


@require_POST
@login_required
def delete(request, pk):
    _staff(request)
    r = get_object_or_404(Recognition.objects.filter(church=request.user.church), pk=pk)
    year, month = _params(request.POST)
    r.delete()
    messages.success(request, "Recognition removed.")
    return _back(year, month)
