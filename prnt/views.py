"""HTML views for accounts, subscriptions, articles and newsletters."""

from functools import wraps

from django.contrib.auth import login
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from .access import is_editor
from .forms import (
    EditorNewsletterForm,
    JournalistArticleForm,
    JournalistNewsletterForm,
    ReaderSubscriptionForm,
    RegistrationForm,
)
from .models import (
    Article,
    CustomUser,
    Journalist,
    Newsletter,
)


def _visible_articles(request):
    """Return approved articles and drafts visible to editors or the author."""
    user = request.user
    articles = Article.objects.all()
    if is_editor(user, request):
        return articles
    if user.role == CustomUser.Role.JOURNALIST:
        return articles.filter(Q(approved=True) | Q(author__user=user))
    return articles.filter(approved=True)


def editor_required(view_func):
    """Restrict a view to users with the Editor role or group."""

    @wraps(view_func)
    def wrapped_view(request, *args, **kwargs):
        """Reject non-editors before dispatching to the protected view."""
        if not is_editor(request.user, request):
            raise PermissionDenied
        return view_func(request, *args, **kwargs)

    return wrapped_view


def register(request):
    """Register and authenticate a new account."""
    if request.user.is_authenticated:
        return redirect('article_list')

    form = RegistrationForm(
        request.POST if request.method == 'POST' else None
    )
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        login(request, user)
        return redirect('article_list')

    return render(request, 'registration/register.html', {'form': form})


@login_required
@require_http_methods(['GET', 'POST'])
def subscription_manage(request):
    """Save reader subscriptions and return to articles after a valid POST."""
    if request.user.role != CustomUser.Role.READER:
        raise PermissionDenied
    form = ReaderSubscriptionForm(
        request.POST if request.method == 'POST' else None,
        initial={
            'subscribed_publishers': request.user.subscribed_publishers.all(),
            'subscribed_journalists': (
                request.user.subscribed_journalists.all()
            ),
        },
    )
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            request.user.subscribed_publishers.set(
                form.cleaned_data['subscribed_publishers']
            )
            request.user.subscribed_journalists.set(
                form.cleaned_data['subscribed_journalists']
            )
        return redirect('article_list')
    return render(request, 'prnt/subscription_form.html', {'form': form})


@login_required
@permission_required('prnt.view_newsletter', raise_exception=True)
def newsletter_list(request):
    """Render newsletters visible to the authenticated user."""
    newsletters = Newsletter.objects.select_related('author').order_by(
        '-created_at'
    )
    return render(
        request,
        'prnt/newsletter_list.html',
        {
            'newsletters': newsletters,
            'can_create': request.user.has_perm('prnt.add_newsletter'),
        },
    )


@login_required
@permission_required('prnt.view_newsletter', raise_exception=True)
def newsletter_detail(request, pk):
    """Render a newsletter with its approved articles only."""
    newsletter = get_object_or_404(
        Newsletter.objects.select_related('author').prefetch_related(
            Prefetch(
                'articles', queryset=Article.objects.filter(approved=True)
            )
        ),
        pk=pk,
    )
    return render(
        request,
        'prnt/newsletter_detail.html',
        {
            'newsletter': newsletter,
            'can_edit': request.user.has_perm('prnt.change_newsletter'),
            'can_delete': (
                request.user.role == CustomUser.Role.JOURNALIST
                and newsletter.author.user_id == request.user.pk
                and request.user.has_perm('prnt.delete_newsletter')
            ),
        },
    )


@login_required
@permission_required('prnt.add_newsletter', raise_exception=True)
def newsletter_create(request):
    """Create a journalist's newsletter with approved articles only."""
    if request.user.role != CustomUser.Role.JOURNALIST:
        raise PermissionDenied
    journalist = get_object_or_404(Journalist, user=request.user)
    form = JournalistNewsletterForm(
        request.POST if request.method == 'POST' else None
    )
    if form.is_valid():
        newsletter = form.save(commit=False)
        newsletter.author = journalist
        newsletter.save()
        form.save_m2m()
        return redirect('newsletter_detail', pk=newsletter.pk)

    return render(
        request,
        'prnt/newsletter_form.html',
        {'form': form, 'is_edit': False},
    )


@login_required
@permission_required('prnt.change_newsletter', raise_exception=True)
def newsletter_update(request, pk):
    """Let the author or an editor update a newsletter's approved articles."""
    newsletter = get_object_or_404(Newsletter, pk=pk)
    is_editor_user = is_editor(request.user, request)
    is_journalist = request.user.role == CustomUser.Role.JOURNALIST
    if not is_editor_user and not is_journalist:
        raise PermissionDenied
    if is_journalist and newsletter.author.user_id != request.user.pk:
        raise PermissionDenied

    form_class = (
        EditorNewsletterForm
        if is_editor_user
        else JournalistNewsletterForm
    )
    form = form_class(
        request.POST if request.method == 'POST' else None,
        instance=newsletter,
    )
    if form.is_valid():
        form.save()
        return redirect('newsletter_detail', pk=newsletter.pk)

    return render(
        request,
        'prnt/newsletter_form.html',
        {'form': form, 'is_edit': True, 'newsletter': newsletter},
    )


@login_required
@permission_required('prnt.delete_newsletter', raise_exception=True)
@require_http_methods(['GET', 'POST'])
def newsletter_delete(request, pk):
    """Allow a journalist to delete their own newsletter."""
    newsletter = get_object_or_404(
        Newsletter.objects.select_related('author'), pk=pk
    )
    if (
        request.user.role != CustomUser.Role.JOURNALIST
        or newsletter.author.user_id != request.user.pk
    ):
        raise PermissionDenied
    if request.method == 'POST':
        newsletter.delete()
        return redirect('newsletter_list')
    return render(
        request,
        'prnt/newsletter_confirm_delete.html',
        {'newsletter': newsletter},
    )


@login_required
@permission_required('prnt.view_article', raise_exception=True)
def article_list(request):
    """List articles visible to the current user and role-specific actions."""
    articles = _visible_articles(request).select_related(
        'author',
        'publisher',
    )
    return render(
        request,
        'prnt/article_list.html',
        {
            'articles': articles.order_by('-created_at'),
            'can_review': is_editor(request.user, request),
            'can_create': (
                request.user.role == CustomUser.Role.JOURNALIST
                and request.user.has_perm('prnt.add_article')
            ),
        },
    )


@login_required
@permission_required('prnt.add_article', raise_exception=True)
def article_create(request):
    """Create an unapproved article attributed to the current journalist."""
    if request.user.role != CustomUser.Role.JOURNALIST:
        raise PermissionDenied
    journalist = get_object_or_404(Journalist, user=request.user)
    form = JournalistArticleForm(
        request.POST if request.method == 'POST' else None,
        journalist=journalist,
    )
    if request.method == 'POST' and form.is_valid():
        article = form.save(commit=False)
        article.author = journalist
        article.save()
        return redirect('article_detail', pk=article.pk)

    return render(request, 'prnt/article_form.html', {'form': form})


@login_required
@permission_required('prnt.view_article', raise_exception=True)
def article_detail(request, pk):
    """Render an article if it is visible to the authenticated user."""
    articles = _visible_articles(request).select_related(
        'author',
        'publisher',
    )
    article = get_object_or_404(articles, pk=pk)
    return render(
        request,
        'prnt/article_detail.html',
        {
            'article': article,
            'can_manage': _can_manage_article(request, article),
            'can_publish': (
                request.user.role == CustomUser.Role.JOURNALIST
                and article.author_id is not None
                and article.author.user_id == request.user.pk
                and article.publisher_id is None
                and not article.approved
            ),
        },
    )


def _can_manage_article(request, article):
    """Return whether the user is an editor or the article's journalist."""
    user = request.user
    return is_editor(user, request) or (
        user.role == CustomUser.Role.JOURNALIST
        and article.author_id is not None
        and article.author.user_id == user.pk
    )


def _get_manageable_article(request, pk, *, for_update=False):
    """Return an authorized article, optionally locking it for an update."""
    articles = Article.objects.all()
    if for_update:
        articles = articles.select_for_update()
    else:
        articles = articles.select_related('author')
    article = get_object_or_404(articles, pk=pk)
    if not _can_manage_article(request, article):
        raise PermissionDenied
    return article


@login_required
@permission_required('prnt.change_article', raise_exception=True)
@transaction.atomic
def article_update(request, pk):
    """Edit an article, returning it to review if a new publisher is set."""
    article = _get_manageable_article(request, pk, for_update=True)
    previous_publisher_id = article.publisher_id
    form = JournalistArticleForm(
        request.POST if request.method == 'POST' else None,
        instance=article,
        journalist=article.author,
    )
    if request.method == 'POST' and form.is_valid():
        article = form.save(commit=False)
        if (
            article.publisher_id
            and article.publisher_id != previous_publisher_id
        ):
            article.approved = False
        article.save()
        return redirect('article_detail', pk=article.pk)

    return render(
        request,
        'prnt/article_form.html',
        {'form': form, 'is_edit': True, 'article': article},
    )


@login_required
@require_POST
@transaction.atomic
def article_publish(request, pk):
    """Publish the journalist's independent article, once, via POST."""
    article = get_object_or_404(
        Article.objects.select_for_update(), pk=pk
    )
    if (
        request.user.role != CustomUser.Role.JOURNALIST
        or article.author_id is None
        or article.author.user_id != request.user.pk
        or article.publisher_id is not None
    ):
        raise PermissionDenied
    if not article.approved:
        article.approved = True
        article.save(update_fields=['approved'])
    return redirect('article_detail', pk=article.pk)


@login_required
@permission_required('prnt.delete_article', raise_exception=True)
@require_http_methods(['GET', 'POST'])
def article_delete(request, pk):
    """Let editors and the author journalist delete an article."""
    article = _get_manageable_article(request, pk)
    if request.method == 'POST':
        article.delete()
        return redirect('article_list')
    return render(
        request,
        'prnt/article_confirm_delete.html',
        {'article': article},
    )


@login_required
@editor_required
def article_review_list(request):
    """List unapproved articles for users with the Editor role or group."""
    articles = Article.objects.filter(approved=False).select_related(
        'author',
        'publisher',
    ).order_by('-created_at')
    return render(
        request,
        'prnt/article_review_list.html',
        {'articles': articles},
    )


@login_required
@editor_required
@require_POST
def article_approve(request, pk):
    """Approve a pending article and return to the review list."""
    article = get_object_or_404(Article, pk=pk, approved=False)
    article.approved = True
    article.save(update_fields=['approved'])
    return redirect('article_review_list')
