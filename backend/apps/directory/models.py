from django.db import models


class Office(models.Model):
    """Configurable hierarchy: University > Campus > Division > Office > Unit (SRS slide 7).
    Names must be validated against the approved ZPPSU structure before activation."""
    class Level(models.TextChoices):
        UNIVERSITY = "university", "University"
        CAMPUS = "campus", "Campus"
        DIVISION = "division", "Division"
        OFFICE = "office", "Office"
        UNIT = "unit", "Unit"

    name = models.CharField(max_length=200)
    code = models.SlugField(max_length=40, unique=True)
    level = models.CharField(max_length=20, choices=Level.choices, default=Level.OFFICE)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    is_active = models.BooleanField(default=False, help_text="Activate only after validation against the approved structure.")
    validated = models.BooleanField(default=False)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name
