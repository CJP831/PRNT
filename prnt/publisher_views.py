"""Editor-facing publisher and profile management."""

from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models.deletion import ProtectedError
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from .access import is_editor
from .forms import EditorProfileForm, JournalistProfileForm, PublisherForm
from .models import Editor, Journalist, Publisher


def publisher_manager_required(view_func):
    """Allow editors and superusers to manage publishers."""
    @wraps(view_func)
    def wrapped_view(request, *args, **kwargs):
        """Reject authenticated users without publisher-management access."""
        if not (
            request.user.is_superuser or is_editor(request.user, request)
        ):
            raise PermissionDenied
        return view_func(request, *args, **kwargs)
    return wrapped_view


@login_required
@publisher_manager_required
def publisher_list(request):
    """List publishers and available editor and journalist profiles."""
    return render(request, 'prnt/publisher_list.html', {
        'publishers': Publisher.objects.order_by('name', 'pk'),
        'editors': Editor.objects.order_by('name', 'pk'),
        'journalists': Journalist.objects.order_by('name', 'pk'),
    })


@login_required
@publisher_manager_required
def publisher_detail(request, pk):
    """Display a publisher and its associated editors and journalists."""
    publisher = get_object_or_404(
        Publisher.objects.prefetch_related('editors', 'journalists'), pk=pk
    )
    return render(
        request, 'prnt/publisher_detail.html', {'publisher': publisher}
    )


@login_required
@publisher_manager_required
def publisher_create(request):
    """Create a publisher and assign profiles from a validated form."""
    form = PublisherForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        publisher = form.save()
        return redirect('publisher_detail', pk=publisher.pk)
    return render(request, 'prnt/publisher_form.html', {'form': form})


@login_required
@publisher_manager_required
def publisher_update(request, pk):
    """Update a publisher's name and profile memberships."""
    publisher = get_object_or_404(Publisher, pk=pk)
    form = PublisherForm(
        request.POST if request.method == 'POST' else None, instance=publisher
    )
    if request.method == 'POST' and form.is_valid():
        form.save()
        return redirect('publisher_detail', pk=publisher.pk)
    return render(request, 'prnt/publisher_form.html', {
        'form': form, 'publisher': publisher,
    })


@login_required
@publisher_manager_required
@require_http_methods(['GET', 'POST'])
def publisher_delete(request, pk):
    """Confirm and delete a publisher unless protected articles exist.

    GET displays a confirmation; POST deletes the publisher or displays an
    error when articles still reference it.
    """
    publisher = get_object_or_404(Publisher, pk=pk)
    if request.method == 'POST':
        try:
            publisher.delete()
        except ProtectedError:
            messages.error(
                request,
                'This publisher cannot be deleted while it has articles.',
            )
            return redirect('publisher_detail', pk=pk)
        return redirect('publisher_list')
    return render(request, 'prnt/publisher_confirm_delete.html', {
        'publisher': publisher,
    })


@login_required
@publisher_manager_required
def user_role_list(request):
    """Legacy, unrouted role-management view; role changes are unsupported."""
    return render(request, 'prnt/user_role_list.html', {
        'accounts': CustomUser.objects.order_by('username'),
    })


@login_required
@publisher_manager_required
def user_role_update(request, pk):
    """Legacy, unrouted role-management view; role changes are unsupported."""
    account = get_object_or_404(CustomUser, pk=pk)
    if account.is_superuser:
        raise PermissionDenied
    form = UserRoleForm(
        request.POST if request.method == 'POST' else None, instance=account
    )
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, f'Updated role for {account.username}.')
        return redirect('user_role_list')
    return render(request, 'prnt/user_role_form.html', {
        'form': form, 'account': account,
    })


def profile_type(kind):
    """Return the model, form and label for a profile kind, or raise 404."""
    if kind == 'editor':
        return Editor, EditorProfileForm, 'Editor'
    if kind == 'journalist':
        return Journalist, JournalistProfileForm, 'Journalist'
    raise Http404('Unknown profile type.')


@login_required
@publisher_manager_required
def profile_create(request, kind):
    """Create an editor or journalist profile from a validated form."""
    _, form_class, label = profile_type(kind)
    form = form_class(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        form.save()
        return redirect('publisher_list')
    return render(request, 'prnt/profile_form.html', {
        'form': form, 'label': label,
    })


@login_required
@publisher_manager_required
def profile_update(request, kind, pk):
    """Edit an editor or journalist profile and its optional account link."""
    model, form_class, label = profile_type(kind)
    profile = get_object_or_404(model, pk=pk)
    form = form_class(
        request.POST if request.method == 'POST' else None, instance=profile
    )
    if request.method == 'POST' and form.is_valid():
        form.save()
        return redirect('publisher_list')
    return render(request, 'prnt/profile_form.html', {
        'form': form, 'label': label, 'profile': profile,
    })
