from django.db import models


class ConsumedPass(models.Model):
    issuer = models.CharField(max_length=32)
    identifier = models.UUIDField()
    expires_at = models.DateTimeField(db_index=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["issuer", "identifier"], name="unique_service_pass"
            )
        ]
