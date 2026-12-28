"""Stories optional plugin registration."""
from __future__ import annotations


def register_stories_plugin(app) -> None:
    from plugins.stories.story import story_bp

    if story_bp.name not in app.blueprints:
        app.register_blueprint(story_bp)
