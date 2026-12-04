"""REST serializers for users and publication resources."""

from django.contrib.auth import get_user_model
from rest_framework import serializers

from .models import Article, Journalist, Newsletter, Publisher


class UserSerializer(serializers.ModelSerializer):
    """Expose public account fields and read-only Reader subscriptions."""

    subscribed_publishers = serializers.PrimaryKeyRelatedField(
        many=True,
        read_only=True,
    )
    subscribed_journalists = serializers.PrimaryKeyRelatedField(
        many=True,
        read_only=True,
    )

    class Meta:
        """Define the serialized account fields."""

        model = get_user_model()
        fields = (
            'id',
            'username',
            'email',
            'role',
            'subscribed_publishers',
            'subscribed_journalists',
        )

    def to_representation(self, instance):
        """Hide any legacy subscription links from non-reader accounts."""
        data = super().to_representation(instance)
        if instance.role != instance.Role.READER:
            data['subscribed_publishers'] = []
            data['subscribed_journalists'] = []
        return data


class JournalistSerializer(serializers.ModelSerializer):
    """Serialize a journalist's public profile."""

    class Meta:
        """Define the serialized journalist fields."""

        model = Journalist
        fields = ('id', 'name')


class PublisherSerializer(serializers.ModelSerializer):
    """Serialize a publisher and its associated editors and journalists."""

    editors = serializers.StringRelatedField(many=True)
    journalists = serializers.StringRelatedField(many=True)

    class Meta:
        """Define the serialized publisher fields."""

        model = Publisher
        fields = ('id', 'name', 'editors', 'journalists')


class ArticleSerializer(serializers.ModelSerializer):
    """Serialize articles with read-only authorship and approval data."""

    author = serializers.StringRelatedField(read_only=True)
    publisher = serializers.StringRelatedField(read_only=True)

    class Meta:
        """Define the article fields exposed through the API."""

        model = Article
        fields = (
            'id',
            'title',
            'content',
            'created_at',
            'approved',
            'author',
            'publisher',
        )
        read_only_fields = (
            'id',
            'created_at',
            'approved',
            'author',
            'publisher',
        )


class NewsletterSerializer(serializers.ModelSerializer):
    """Serialize a newsletter with its author and linked articles."""

    author = serializers.StringRelatedField(read_only=True)
    articles = serializers.SerializerMethodField()

    def get_articles(self, newsletter):
        """Return the ids of the newsletter's approved articles only."""
        return [
            article.pk for article in newsletter.articles.all()
            if article.approved
        ]

    class Meta:
        """Define the newsletter fields exposed through the API."""

        model = Newsletter
        fields = (
            'id',
            'title',
            'description',
            'created_at',
            'author',
            'articles',
        )
        read_only_fields = ('id', 'created_at')
