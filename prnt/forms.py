"""Forms for registration, subscriptions, publishers and content management."""

from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.db.models import Q

from .models import (
    Article,
    CustomUser,
    Editor,
    Journalist,
    Newsletter,
    Publisher,
)


class RegistrationForm(UserCreationForm):
    """Collect credentials, a required email, and an account role."""

    email = forms.EmailField(
        required=True,
        help_text='Used for article notifications; must be unique.',
    )

    class Meta(UserCreationForm.Meta):
        """Limit public registration to account identity and role fields."""

        model = CustomUser
        fields = ('username', 'email', 'role')


class ReaderSubscriptionForm(forms.Form):
    """Select publishers and journalists followed by a reader."""

    subscribed_publishers = forms.ModelMultipleChoiceField(
        label='Publishers',
        queryset=Publisher.objects.order_by('name', 'pk'),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )
    subscribed_journalists = forms.ModelMultipleChoiceField(
        label='Journalists',
        queryset=Journalist.objects.order_by('name', 'pk'),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )


class PublisherForm(forms.ModelForm):
    """Edit a publisher and its associated profiles."""

    class Meta:
        """Expose the publisher name and associated profiles."""

        model = Publisher
        fields = ('name', 'editors', 'journalists')


class EditorProfileForm(forms.ModelForm):
    """Edit an editor profile and optionally link an editor account."""

    class Meta:
        """Expose the editor's name and optional account."""

        model = Editor
        fields = ('name', 'user')

    def __init__(self, *args, **kwargs):
        """Restrict the account choices to editors."""
        super().__init__(*args, **kwargs)
        self.fields['user'].queryset = CustomUser.objects.filter(
            role=CustomUser.Role.EDITOR
        )


class JournalistProfileForm(forms.ModelForm):
    """Edit a journalist profile and optionally link a journalist account."""

    class Meta:
        """Expose the journalist's name and optional account."""

        model = Journalist
        fields = ('name', 'user')

    def __init__(self, *args, **kwargs):
        """Restrict account choices to journalists and explain reassignment."""
        super().__init__(*args, **kwargs)
        self.fields['user'].queryset = CustomUser.objects.filter(
            role=CustomUser.Role.JOURNALIST
        )
        self.fields['user'].help_text = (
            'Changing the linked account changes who can manage this '
            'profile\'s articles and newsletters.'
        )


class JournalistArticleForm(forms.ModelForm):
    """Collect an article's title, body and independent/publisher choice.

    Publisher choices include the journalist's memberships and the article's
    current publisher. An empty choice means an independent article.
    """

    class Meta:
        """Restrict journalist article submissions to editable content."""

        model = Article
        fields = ('title', 'content', 'publisher')

    def __init__(self, *args, journalist=None, **kwargs):
        """Set available publishers, or hide the field without an author."""
        super().__init__(*args, **kwargs)
        if journalist is None:
            del self.fields['publisher']
            return
        publishers = Publisher.objects.filter(journalists=journalist)
        current = self.instance.publisher_id
        if current:
            publishers = Publisher.objects.filter(
                Q(journalists=journalist) | Q(pk=current)
            )
        field = self.fields['publisher']
        field.queryset = publishers.distinct().order_by('name', 'pk')
        field.empty_label = 'Independent (no publisher)'
        field.required = False
        field.label = 'Publish under'


class ApprovedArticlesMixin:
    """Offer only approved articles when choosing newsletter content."""

    def __init__(self, *args, **kwargs):
        """Limit the articles field to approved articles."""
        super().__init__(*args, **kwargs)
        self.fields['articles'].queryset = Article.objects.filter(
            approved=True
        ).order_by('-created_at', 'pk')


class JournalistNewsletterForm(ApprovedArticlesMixin, forms.ModelForm):
    """Collect newsletter content and its included articles."""

    class Meta:
        """Restrict newsletter edits to content and article links."""

        model = Newsletter
        fields = ('title', 'description', 'articles')


class EditorNewsletterForm(ApprovedArticlesMixin, forms.ModelForm):
    """Allow editors to update newsletter content and its journalist author."""

    author = forms.ModelChoiceField(queryset=Journalist.objects.all())

    class Meta:
        """Expose editable newsletter content, author, and article links."""

        model = Newsletter
        fields = ('title', 'description', 'author', 'articles')
