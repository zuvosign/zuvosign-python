"""The API's resources, one class per group of routes: sync classes first, then the async ones.

Methods take a params dict, keyword arguments, or both (keyword arguments win), and return the API's JSON as dicts
typed by zuvosign.types. Every write takes idempotency_key=; without it the SDK makes one and keeps it for every retry.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, AsyncIterator, Iterator, Optional, Sequence, Union, cast

from ._files import FileInput
from ._http import DownloadedFile, merge, pages_cursor
from .errors import APIError, events_feed_error
from .types import (
    BrandGetResponse,
    ContactsCreateParams,
    ContactsCreateResponse,
    ContactsDeleteResponse,
    ContactsListParams,
    ContactsListResponse,
    Envelope,
    EnvelopesAddDocumentParams,
    EnvelopesCreateParams,
    EnvelopesDeleteResponse,
    EnvelopesDownloadParams,
    EnvelopesEmbeddedSigningParams,
    EnvelopesEmbeddedSigningResponse,
    EnvelopesEventsResponse,
    EnvelopesListParams,
    EnvelopesListResponse,
    EnvelopesRemindParams,
    EnvelopesScheduleParams,
    EnvelopesSetFieldsParamsField,
    EnvelopesSetLabelsParams,
    EnvelopesUpdateParams,
    EnvelopesUseFormFieldsParams,
    EnvelopesVoidParams,
    Event,
    EventsListParams,
    EventsListResponse,
    LabelsCreateParams,
    LabelsCreateResponse,
    LabelsDeleteResponse,
    LabelsListResponse,
    LabelsUpdateParams,
    LabelsUpdateResponse,
    RecipientsAddParams,
    RecipientsReplaceParams,
    RecipientsUpdateParams,
    TeamActivityParams,
    TeamActivityResponse,
    TeamGetResponse,
    Template,
    TemplatesBulkSendParams,
    TemplatesBulkSendResponse,
    TemplatesCreateParams,
    TemplatesCreateShareLinkParams,
    TemplatesCreateShareLinkResponse,
    TemplatesListResponse,
    TemplatesSendParams,
    TestModeClockParams,
    TestModeClockResponse,
    TestModeDeleteDataResponse,
    TestModeMailParams,
    TestModeMailResponse,
    WebhookDelivery,
    WebhookEndpoint,
    WebhookEndpointsCreateParams,
    WebhookEndpointsDeleteResponse,
    WebhookEndpointsDeliveriesParams,
    WebhookEndpointsDeliveriesResponse,
    WebhookEndpointsListResponse,
    WebhookEndpointsRollSecretParams,
    WebhookEndpointsUpdateParams,
)
from .types import Usage as Usage_

if TYPE_CHECKING:
    from ._client import AsyncZuvoSign, ZuvoSign


class _Resource:
    def __init__(self, client: "ZuvoSign") -> None:
        self._c = client


class _AsyncResource:
    def __init__(self, client: "AsyncZuvoSign") -> None:
        self._c = client


class Envelopes(_Resource):
    """Envelopes: documents, the people who sign them and their fields."""

    def create(
        self,
        params: Optional[EnvelopesCreateParams] = None,
        *,
        files: Optional[Union[FileInput, Sequence[FileInput]]] = None,
        idempotency_key: Optional[str] = None,
        **kwargs: Any,
    ) -> Envelope:
        """Make an envelope as a draft, or send it at once with send=True.

        With files=[...] the files go as multipart parts; without, give documents=[{file_name, content_base64}].
        """
        return cast(Envelope, self._c._call("postEnvelopes", body=merge(params, **kwargs), files=files, idempotency_key=idempotency_key))

    def list(self, params: Optional[EnvelopesListParams] = None, **kwargs: Any) -> EnvelopesListResponse:
        """One page of envelopes, newest first (data, has_more, next_cursor)."""
        return cast(EnvelopesListResponse, self._c._call("getEnvelopes", query=merge(params, **kwargs)))

    def list_all(self, params: Optional[EnvelopesListParams] = None, **kwargs: Any) -> Iterator[Envelope]:
        """Every envelope that matches, across all pages."""
        query = merge(params, **kwargs)
        while True:
            page = self.list(**query)
            for item in page["data"]:
                yield item
            go, nxt = pages_cursor(page, "cursor", "next_cursor", query.get("cursor"))
            if not go:
                return
            query["cursor"] = nxt

    def get(self, id: str) -> Envelope:
        return cast(Envelope, self._c._call("getEnvelopesById", {"id": id}))

    def update(self, id: str, params: Optional[EnvelopesUpdateParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> Envelope:
        """Change a draft's settings (title, message, order, expiry, reminders, external_id, metadata)."""
        return cast(Envelope, self._c._call("patchEnvelopesById", {"id": id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    def delete(self, id: str, *, idempotency_key: Optional[str] = None) -> EnvelopesDeleteResponse:
        return cast(EnvelopesDeleteResponse, self._c._call("deleteEnvelopesById", {"id": id}, idempotency_key=idempotency_key))

    def add_document(
        self,
        id: str,
        file: Optional[FileInput] = None,
        params: Optional[EnvelopesAddDocumentParams] = None,
        *,
        idempotency_key: Optional[str] = None,
        **kwargs: Any,
    ) -> Envelope:
        """Add one document to a draft: a file (path, bytes, file object, (name, data)), or file_name and content_base64."""
        if file is not None:
            return cast(Envelope, self._c._call("postEnvelopesByIdDocuments", {"id": id}, files=[file], idempotency_key=idempotency_key))
        return cast(Envelope, self._c._call("postEnvelopesByIdDocuments", {"id": id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    def remove_document(self, id: str, index: int, *, idempotency_key: Optional[str] = None) -> Envelope:
        return cast(Envelope, self._c._call("deleteEnvelopesByIdDocumentsByIndex", {"id": id, "index": index}, idempotency_key=idempotency_key))

    def set_fields(self, id: str, fields: Sequence[EnvelopesSetFieldsParamsField], *, idempotency_key: Optional[str] = None) -> Envelope:
        """Replace every field of a draft."""
        return cast(Envelope, self._c._call("putEnvelopesByIdFields", {"id": id}, body={"fields": list(fields)}, idempotency_key=idempotency_key))

    def set_labels(self, id: str, params: Optional[EnvelopesSetLabelsParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> Envelope:
        """Put labels on an envelope (add=[...]) or take them off (remove=[...]). Turned on per account."""
        return cast(Envelope, self._c._call("postEnvelopesByIdLabels", {"id": id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    def use_form_fields(self, id: str, index: int, params: Optional[EnvelopesUseFormFieldsParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> Envelope:
        """Turn the PDF's own form fields of document `index` into fields for one person (recipient_id)."""
        return cast(Envelope, self._c._call("postEnvelopesByIdDocumentsByIndexUseFormFields", {"id": id, "index": index}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    def send(self, id: str, *, idempotency_key: Optional[str] = None) -> Envelope:
        return cast(Envelope, self._c._call("postEnvelopesByIdSend", {"id": id}, idempotency_key=idempotency_key))

    def schedule(self, id: str, params: Optional[EnvelopesScheduleParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> Envelope:
        """Send later: send_at (and send_zone)."""
        return cast(Envelope, self._c._call("postEnvelopesByIdSchedule", {"id": id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    def void(self, id: str, params: Optional[EnvelopesVoidParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> Envelope:
        """Stop a sent envelope (reason is optional)."""
        return cast(Envelope, self._c._call("postEnvelopesByIdVoid", {"id": id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    def remind(self, id: str, params: Optional[EnvelopesRemindParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> Envelope:
        """Remind everyone whose turn it is, or one person (recipient_id)."""
        return cast(Envelope, self._c._call("postEnvelopesByIdRemind", {"id": id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    def correct(self, id: str, *, idempotency_key: Optional[str] = None) -> Envelope:
        """A new draft copied from this envelope, to fix and send again."""
        return cast(Envelope, self._c._call("postEnvelopesByIdCorrect", {"id": id}, idempotency_key=idempotency_key))

    def events(self, id: str) -> EnvelopesEventsResponse:
        """The envelope's history."""
        return cast(EnvelopesEventsResponse, self._c._call("getEnvelopesByIdEvents", {"id": id}))

    def download(self, id: str, params: Optional[EnvelopesDownloadParams] = None, **kwargs: Any) -> DownloadedFile:
        """The file as bytes: file="signed" (default), "original", "audit_trail" or "zip"; document=<index>.

        data = client.envelopes.download("env_...", file="signed")
        data.save_to("signed.pdf")
        """
        return cast(DownloadedFile, self._c._call("getEnvelopesByIdDownload", {"id": id}, query=merge(params, **kwargs)))

    def embedded_signing(
        self, id: str, recipient_id: str, params: Optional[EnvelopesEmbeddedSigningParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any
    ) -> EnvelopesEmbeddedSigningResponse:
        """A one-time URL (5 minutes) that shows an embedded person the signing page inside your own site."""
        return cast(
            EnvelopesEmbeddedSigningResponse,
            self._c._call("postEnvelopesByIdRecipientsByRecipientIdEmbeddedSigning", {"id": id, "recipient_id": recipient_id}, body=merge(params, **kwargs), idempotency_key=idempotency_key),
        )


class Recipients(_Resource):
    """The people on an envelope."""

    def add(self, envelope_id: str, params: Optional[RecipientsAddParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> Envelope:
        return cast(Envelope, self._c._call("postEnvelopesByIdRecipients", {"id": envelope_id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    def update(self, envelope_id: str, recipient_id: str, params: Optional[RecipientsUpdateParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> Envelope:
        return cast(
            Envelope,
            self._c._call("patchEnvelopesByIdRecipientsByRecipientId", {"id": envelope_id, "recipient_id": recipient_id}, body=merge(params, **kwargs), idempotency_key=idempotency_key),
        )

    def remove(self, envelope_id: str, recipient_id: str, *, idempotency_key: Optional[str] = None) -> Envelope:
        return cast(Envelope, self._c._call("deleteEnvelopesByIdRecipientsByRecipientId", {"id": envelope_id, "recipient_id": recipient_id}, idempotency_key=idempotency_key))

    def replace(self, envelope_id: str, recipient_id: str, params: Optional[RecipientsReplaceParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> Envelope:
        """Put someone else in a person's place after sending (their old link stops working)."""
        return cast(
            Envelope,
            self._c._call("postEnvelopesByIdRecipientsByRecipientIdReplace", {"id": envelope_id, "recipient_id": recipient_id}, body=merge(params, **kwargs), idempotency_key=idempotency_key),
        )


class Templates(_Resource):
    """Templates: documents with roles and fields, sent again and again."""

    def list(self) -> TemplatesListResponse:
        return cast(TemplatesListResponse, self._c._call("getTemplates"))

    def get(self, id: str) -> Template:
        return cast(Template, self._c._call("getTemplatesById", {"id": id}))

    def create(self, params: Optional[TemplatesCreateParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> Template:
        """Make a template from an envelope (envelope_id, name, roles)."""
        return cast(Template, self._c._call("postTemplates", body=merge(params, **kwargs), idempotency_key=idempotency_key))

    def send(self, id: str, params: Optional[TemplatesSendParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> Envelope:
        return cast(Envelope, self._c._call("postTemplatesByIdSend", {"id": id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    def bulk_send(self, id: str, params: Optional[TemplatesBulkSendParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> TemplatesBulkSendResponse:
        return cast(TemplatesBulkSendResponse, self._c._call("postTemplatesByIdBulkSend", {"id": id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    def create_share_link(
        self, id: str, params: Optional[TemplatesCreateShareLinkParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any
    ) -> TemplatesCreateShareLinkResponse:
        """A public link for a template (live keys only)."""
        return cast(TemplatesCreateShareLinkResponse, self._c._call("postTemplatesByIdShareLinks", {"id": id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))


class Events(_Resource):
    """Events in sequence order, to catch up on missed webhook deliveries."""

    def list(self, params: Optional[EventsListParams] = None, **kwargs: Any) -> EventsListResponse:
        """Events after the sequence number `after`, oldest first (data, has_more, next_after)."""
        try:
            return cast(EventsListResponse, self._c._call("getEvents", query=merge(params, **kwargs)))
        except APIError as e:
            raise events_feed_error(e) from None

    def list_all(self, params: Optional[EventsListParams] = None, **kwargs: Any) -> Iterator[Event]:
        """Every event after `after`, across all pages."""
        query = merge(params, **kwargs)
        while True:
            page = self.list(**query)
            for item in page["data"]:
                yield item
            go, nxt = pages_cursor(page, "after", "next_after", query.get("after"))
            if not go:
                return
            query["after"] = nxt


class WebhookEndpoints(_Resource):
    """Webhook endpoints and their deliveries."""

    def create(self, params: Optional[WebhookEndpointsCreateParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> WebhookEndpoint:
        """Add an endpoint (url, events). The signing secret is in this answer only: keep it."""
        return cast(WebhookEndpoint, self._c._call("postWebhookEndpoints", body=merge(params, **kwargs), idempotency_key=idempotency_key))

    def list(self) -> WebhookEndpointsListResponse:
        return cast(WebhookEndpointsListResponse, self._c._call("getWebhookEndpoints"))

    def get(self, id: str) -> WebhookEndpoint:
        return cast(WebhookEndpoint, self._c._call("getWebhookEndpointsById", {"id": id}))

    def update(self, id: str, params: Optional[WebhookEndpointsUpdateParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> WebhookEndpoint:
        return cast(WebhookEndpoint, self._c._call("patchWebhookEndpointsById", {"id": id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    def delete(self, id: str, *, idempotency_key: Optional[str] = None) -> WebhookEndpointsDeleteResponse:
        return cast(WebhookEndpointsDeleteResponse, self._c._call("deleteWebhookEndpointsById", {"id": id}, idempotency_key=idempotency_key))

    def roll_secret(self, id: str, params: Optional[WebhookEndpointsRollSecretParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> WebhookEndpoint:
        """A new secret; the old one keeps working for overlap_hours, so both sign while you switch."""
        return cast(WebhookEndpoint, self._c._call("postWebhookEndpointsByIdRollSecret", {"id": id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    def test(self, id: str, *, idempotency_key: Optional[str] = None) -> WebhookDelivery:
        """Send a test.ping event to the endpoint now."""
        return cast(WebhookDelivery, self._c._call("postWebhookEndpointsByIdTest", {"id": id}, idempotency_key=idempotency_key))

    def deliveries(self, id: str, params: Optional[WebhookEndpointsDeliveriesParams] = None, **kwargs: Any) -> WebhookEndpointsDeliveriesResponse:
        return cast(WebhookEndpointsDeliveriesResponse, self._c._call("getWebhookEndpointsByIdDeliveries", {"id": id}, query=merge(params, **kwargs)))

    def resend_delivery(self, delivery_id: str, *, idempotency_key: Optional[str] = None) -> WebhookDelivery:
        return cast(WebhookDelivery, self._c._call("postWebhookDeliveriesByIdResend", {"id": delivery_id}, idempotency_key=idempotency_key))


class TestMode(_Resource):
    """Calls for test keys only: the test inbox, the test clock and clearing test data."""

    __test__ = False  # not a pytest class

    def mail(self, params: Optional[TestModeMailParams] = None, **kwargs: Any) -> TestModeMailResponse:
        """The emails test mode would have sent (nobody real gets them)."""
        return cast(TestModeMailResponse, self._c._call("getTestMail", query=merge(params, **kwargs)))

    def clock(self, params: Optional[TestModeClockParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> TestModeClockResponse:
        """Move test time forward by `hours`, so reminders and expiry happen now."""
        return cast(TestModeClockResponse, self._c._call("postTestClock", body=merge(params, **kwargs), idempotency_key=idempotency_key))

    def delete_data(self, *, idempotency_key: Optional[str] = None) -> TestModeDeleteDataResponse:
        """Delete every test envelope, template and test mail of this application."""
        return cast(TestModeDeleteDataResponse, self._c._call("deleteTestData", idempotency_key=idempotency_key))


class Usage(_Resource):
    def get(self) -> Usage_:
        """This month's documents and calls, and the plan's limits."""
        return cast(Usage_, self._c._call("getUsage"))


class Team(_Resource):
    def get(self) -> TeamGetResponse:
        return cast(TeamGetResponse, self._c._call("getTeam"))

    def activity(self, params: Optional[TeamActivityParams] = None, **kwargs: Any) -> TeamActivityResponse:
        """The team activity log. The keys "from" and "to" are Python words: pass them in params or as **{"from": ...}."""
        return cast(TeamActivityResponse, self._c._call("getTeamActivity", query=merge(params, **kwargs)))


class Contacts(_Resource):
    def list(self, params: Optional[ContactsListParams] = None, **kwargs: Any) -> ContactsListResponse:
        return cast(ContactsListResponse, self._c._call("getContacts", query=merge(params, **kwargs)))

    def create(self, params: Optional[ContactsCreateParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> ContactsCreateResponse:
        return cast(ContactsCreateResponse, self._c._call("postContacts", body=merge(params, **kwargs), idempotency_key=idempotency_key))

    def delete(self, id: str, *, idempotency_key: Optional[str] = None) -> ContactsDeleteResponse:
        return cast(ContactsDeleteResponse, self._c._call("deleteContactsById", {"id": id}, idempotency_key=idempotency_key))


class Labels(_Resource):
    """Labels for your envelopes, private to your account or team (at most 100). Turned on per account."""

    def list(self) -> LabelsListResponse:
        return cast(LabelsListResponse, self._c._call("getLabels"))

    def create(self, params: Optional[LabelsCreateParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> LabelsCreateResponse:
        return cast(LabelsCreateResponse, self._c._call("postLabels", body=merge(params, **kwargs), idempotency_key=idempotency_key))

    def update(self, id: str, params: Optional[LabelsUpdateParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> LabelsUpdateResponse:
        return cast(LabelsUpdateResponse, self._c._call("patchLabelsById", {"id": id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    def delete(self, id: str, *, idempotency_key: Optional[str] = None) -> LabelsDeleteResponse:
        """Delete a label: it comes off every envelope; no envelope is deleted."""
        return cast(LabelsDeleteResponse, self._c._call("deleteLabelsById", {"id": id}, idempotency_key=idempotency_key))


class Brand(_Resource):
    def get(self) -> BrandGetResponse:
        """The team's brand as signers see it (Pro)."""
        return cast(BrandGetResponse, self._c._call("getBrand"))


# ---------------------------------------------------------------- async


class AsyncEnvelopes(_AsyncResource):
    """Envelopes: documents, the people who sign them and their fields."""

    async def create(
        self,
        params: Optional[EnvelopesCreateParams] = None,
        *,
        files: Optional[Union[FileInput, Sequence[FileInput]]] = None,
        idempotency_key: Optional[str] = None,
        **kwargs: Any,
    ) -> Envelope:
        """Make an envelope as a draft, or send it at once with send=True.

        With files=[...] the files go as multipart parts; without, give documents=[{file_name, content_base64}].
        """
        return cast(Envelope, await self._c._call("postEnvelopes", body=merge(params, **kwargs), files=files, idempotency_key=idempotency_key))

    async def list(self, params: Optional[EnvelopesListParams] = None, **kwargs: Any) -> EnvelopesListResponse:
        """One page of envelopes, newest first (data, has_more, next_cursor)."""
        return cast(EnvelopesListResponse, await self._c._call("getEnvelopes", query=merge(params, **kwargs)))

    async def list_all(self, params: Optional[EnvelopesListParams] = None, **kwargs: Any) -> AsyncIterator[Envelope]:
        """Every envelope that matches, across all pages."""
        query = merge(params, **kwargs)
        while True:
            page = await self.list(**query)
            for item in page["data"]:
                yield item
            go, nxt = pages_cursor(page, "cursor", "next_cursor", query.get("cursor"))
            if not go:
                return
            query["cursor"] = nxt

    async def get(self, id: str) -> Envelope:
        return cast(Envelope, await self._c._call("getEnvelopesById", {"id": id}))

    async def update(self, id: str, params: Optional[EnvelopesUpdateParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> Envelope:
        """Change a draft's settings (title, message, order, expiry, reminders, external_id, metadata)."""
        return cast(Envelope, await self._c._call("patchEnvelopesById", {"id": id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    async def delete(self, id: str, *, idempotency_key: Optional[str] = None) -> EnvelopesDeleteResponse:
        return cast(EnvelopesDeleteResponse, await self._c._call("deleteEnvelopesById", {"id": id}, idempotency_key=idempotency_key))

    async def add_document(
        self,
        id: str,
        file: Optional[FileInput] = None,
        params: Optional[EnvelopesAddDocumentParams] = None,
        *,
        idempotency_key: Optional[str] = None,
        **kwargs: Any,
    ) -> Envelope:
        """Add one document to a draft: a file (path, bytes, file object, (name, data)), or file_name and content_base64."""
        if file is not None:
            return cast(Envelope, await self._c._call("postEnvelopesByIdDocuments", {"id": id}, files=[file], idempotency_key=idempotency_key))
        return cast(Envelope, await self._c._call("postEnvelopesByIdDocuments", {"id": id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    async def remove_document(self, id: str, index: int, *, idempotency_key: Optional[str] = None) -> Envelope:
        return cast(Envelope, await self._c._call("deleteEnvelopesByIdDocumentsByIndex", {"id": id, "index": index}, idempotency_key=idempotency_key))

    async def set_fields(self, id: str, fields: Sequence[EnvelopesSetFieldsParamsField], *, idempotency_key: Optional[str] = None) -> Envelope:
        """Replace every field of a draft."""
        return cast(Envelope, await self._c._call("putEnvelopesByIdFields", {"id": id}, body={"fields": list(fields)}, idempotency_key=idempotency_key))

    async def set_labels(self, id: str, params: Optional[EnvelopesSetLabelsParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> Envelope:
        """Put labels on an envelope (add=[...]) or take them off (remove=[...]). Turned on per account."""
        return cast(Envelope, await self._c._call("postEnvelopesByIdLabels", {"id": id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    async def use_form_fields(self, id: str, index: int, params: Optional[EnvelopesUseFormFieldsParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> Envelope:
        """Turn the PDF's own form fields of document `index` into fields for one person (recipient_id)."""
        return cast(Envelope, await self._c._call("postEnvelopesByIdDocumentsByIndexUseFormFields", {"id": id, "index": index}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    async def send(self, id: str, *, idempotency_key: Optional[str] = None) -> Envelope:
        return cast(Envelope, await self._c._call("postEnvelopesByIdSend", {"id": id}, idempotency_key=idempotency_key))

    async def schedule(self, id: str, params: Optional[EnvelopesScheduleParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> Envelope:
        """Send later: send_at (and send_zone)."""
        return cast(Envelope, await self._c._call("postEnvelopesByIdSchedule", {"id": id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    async def void(self, id: str, params: Optional[EnvelopesVoidParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> Envelope:
        """Stop a sent envelope (reason is optional)."""
        return cast(Envelope, await self._c._call("postEnvelopesByIdVoid", {"id": id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    async def remind(self, id: str, params: Optional[EnvelopesRemindParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> Envelope:
        """Remind everyone whose turn it is, or one person (recipient_id)."""
        return cast(Envelope, await self._c._call("postEnvelopesByIdRemind", {"id": id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    async def correct(self, id: str, *, idempotency_key: Optional[str] = None) -> Envelope:
        """A new draft copied from this envelope, to fix and send again."""
        return cast(Envelope, await self._c._call("postEnvelopesByIdCorrect", {"id": id}, idempotency_key=idempotency_key))

    async def events(self, id: str) -> EnvelopesEventsResponse:
        """The envelope's history."""
        return cast(EnvelopesEventsResponse, await self._c._call("getEnvelopesByIdEvents", {"id": id}))

    async def download(self, id: str, params: Optional[EnvelopesDownloadParams] = None, **kwargs: Any) -> DownloadedFile:
        """The file as bytes: file="signed" (default), "original", "audit_trail" or "zip"; document=<index>.

        data = client.envelopes.download("env_...", file="signed")
        data.save_to("signed.pdf")
        """
        return cast(DownloadedFile, await self._c._call("getEnvelopesByIdDownload", {"id": id}, query=merge(params, **kwargs)))

    async def embedded_signing(
        self, id: str, recipient_id: str, params: Optional[EnvelopesEmbeddedSigningParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any
    ) -> EnvelopesEmbeddedSigningResponse:
        """A one-time URL (5 minutes) that shows an embedded person the signing page inside your own site."""
        return cast(
            EnvelopesEmbeddedSigningResponse,
            await self._c._call("postEnvelopesByIdRecipientsByRecipientIdEmbeddedSigning", {"id": id, "recipient_id": recipient_id}, body=merge(params, **kwargs), idempotency_key=idempotency_key),
        )


class AsyncRecipients(_AsyncResource):
    """The people on an envelope."""

    async def add(self, envelope_id: str, params: Optional[RecipientsAddParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> Envelope:
        return cast(Envelope, await self._c._call("postEnvelopesByIdRecipients", {"id": envelope_id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    async def update(self, envelope_id: str, recipient_id: str, params: Optional[RecipientsUpdateParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> Envelope:
        return cast(
            Envelope,
            await self._c._call("patchEnvelopesByIdRecipientsByRecipientId", {"id": envelope_id, "recipient_id": recipient_id}, body=merge(params, **kwargs), idempotency_key=idempotency_key),
        )

    async def remove(self, envelope_id: str, recipient_id: str, *, idempotency_key: Optional[str] = None) -> Envelope:
        return cast(Envelope, await self._c._call("deleteEnvelopesByIdRecipientsByRecipientId", {"id": envelope_id, "recipient_id": recipient_id}, idempotency_key=idempotency_key))

    async def replace(self, envelope_id: str, recipient_id: str, params: Optional[RecipientsReplaceParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> Envelope:
        """Put someone else in a person's place after sending (their old link stops working)."""
        return cast(
            Envelope,
            await self._c._call("postEnvelopesByIdRecipientsByRecipientIdReplace", {"id": envelope_id, "recipient_id": recipient_id}, body=merge(params, **kwargs), idempotency_key=idempotency_key),
        )


class AsyncTemplates(_AsyncResource):
    """Templates: documents with roles and fields, sent again and again."""

    async def list(self) -> TemplatesListResponse:
        return cast(TemplatesListResponse, await self._c._call("getTemplates"))

    async def get(self, id: str) -> Template:
        return cast(Template, await self._c._call("getTemplatesById", {"id": id}))

    async def create(self, params: Optional[TemplatesCreateParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> Template:
        """Make a template from an envelope (envelope_id, name, roles)."""
        return cast(Template, await self._c._call("postTemplates", body=merge(params, **kwargs), idempotency_key=idempotency_key))

    async def send(self, id: str, params: Optional[TemplatesSendParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> Envelope:
        return cast(Envelope, await self._c._call("postTemplatesByIdSend", {"id": id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    async def bulk_send(self, id: str, params: Optional[TemplatesBulkSendParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> TemplatesBulkSendResponse:
        return cast(TemplatesBulkSendResponse, await self._c._call("postTemplatesByIdBulkSend", {"id": id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    async def create_share_link(
        self, id: str, params: Optional[TemplatesCreateShareLinkParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any
    ) -> TemplatesCreateShareLinkResponse:
        """A public link for a template (live keys only)."""
        return cast(TemplatesCreateShareLinkResponse, await self._c._call("postTemplatesByIdShareLinks", {"id": id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))


class AsyncEvents(_AsyncResource):
    """Events in sequence order, to catch up on missed webhook deliveries."""

    async def list(self, params: Optional[EventsListParams] = None, **kwargs: Any) -> EventsListResponse:
        """Events after the sequence number `after`, oldest first (data, has_more, next_after)."""
        try:
            return cast(EventsListResponse, await self._c._call("getEvents", query=merge(params, **kwargs)))
        except APIError as e:
            raise events_feed_error(e) from None

    async def list_all(self, params: Optional[EventsListParams] = None, **kwargs: Any) -> AsyncIterator[Event]:
        """Every event after `after`, across all pages."""
        query = merge(params, **kwargs)
        while True:
            page = await self.list(**query)
            for item in page["data"]:
                yield item
            go, nxt = pages_cursor(page, "after", "next_after", query.get("after"))
            if not go:
                return
            query["after"] = nxt


class AsyncWebhookEndpoints(_AsyncResource):
    """Webhook endpoints and their deliveries."""

    async def create(self, params: Optional[WebhookEndpointsCreateParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> WebhookEndpoint:
        """Add an endpoint (url, events). The signing secret is in this answer only: keep it."""
        return cast(WebhookEndpoint, await self._c._call("postWebhookEndpoints", body=merge(params, **kwargs), idempotency_key=idempotency_key))

    async def list(self) -> WebhookEndpointsListResponse:
        return cast(WebhookEndpointsListResponse, await self._c._call("getWebhookEndpoints"))

    async def get(self, id: str) -> WebhookEndpoint:
        return cast(WebhookEndpoint, await self._c._call("getWebhookEndpointsById", {"id": id}))

    async def update(self, id: str, params: Optional[WebhookEndpointsUpdateParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> WebhookEndpoint:
        return cast(WebhookEndpoint, await self._c._call("patchWebhookEndpointsById", {"id": id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    async def delete(self, id: str, *, idempotency_key: Optional[str] = None) -> WebhookEndpointsDeleteResponse:
        return cast(WebhookEndpointsDeleteResponse, await self._c._call("deleteWebhookEndpointsById", {"id": id}, idempotency_key=idempotency_key))

    async def roll_secret(self, id: str, params: Optional[WebhookEndpointsRollSecretParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> WebhookEndpoint:
        """A new secret; the old one keeps working for overlap_hours, so both sign while you switch."""
        return cast(WebhookEndpoint, await self._c._call("postWebhookEndpointsByIdRollSecret", {"id": id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    async def test(self, id: str, *, idempotency_key: Optional[str] = None) -> WebhookDelivery:
        """Send a test.ping event to the endpoint now."""
        return cast(WebhookDelivery, await self._c._call("postWebhookEndpointsByIdTest", {"id": id}, idempotency_key=idempotency_key))

    async def deliveries(self, id: str, params: Optional[WebhookEndpointsDeliveriesParams] = None, **kwargs: Any) -> WebhookEndpointsDeliveriesResponse:
        return cast(WebhookEndpointsDeliveriesResponse, await self._c._call("getWebhookEndpointsByIdDeliveries", {"id": id}, query=merge(params, **kwargs)))

    async def resend_delivery(self, delivery_id: str, *, idempotency_key: Optional[str] = None) -> WebhookDelivery:
        return cast(WebhookDelivery, await self._c._call("postWebhookDeliveriesByIdResend", {"id": delivery_id}, idempotency_key=idempotency_key))


class AsyncTestMode(_AsyncResource):
    """Calls for test keys only: the test inbox, the test clock and clearing test data."""

    __test__ = False  # not a pytest class

    async def mail(self, params: Optional[TestModeMailParams] = None, **kwargs: Any) -> TestModeMailResponse:
        """The emails test mode would have sent (nobody real gets them)."""
        return cast(TestModeMailResponse, await self._c._call("getTestMail", query=merge(params, **kwargs)))

    async def clock(self, params: Optional[TestModeClockParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> TestModeClockResponse:
        """Move test time forward by `hours`, so reminders and expiry happen now."""
        return cast(TestModeClockResponse, await self._c._call("postTestClock", body=merge(params, **kwargs), idempotency_key=idempotency_key))

    async def delete_data(self, *, idempotency_key: Optional[str] = None) -> TestModeDeleteDataResponse:
        """Delete every test envelope, template and test mail of this application."""
        return cast(TestModeDeleteDataResponse, await self._c._call("deleteTestData", idempotency_key=idempotency_key))


class AsyncUsage(_AsyncResource):
    async def get(self) -> Usage_:
        """This month's documents and calls, and the plan's limits."""
        return cast(Usage_, await self._c._call("getUsage"))


class AsyncTeam(_AsyncResource):
    async def get(self) -> TeamGetResponse:
        return cast(TeamGetResponse, await self._c._call("getTeam"))

    async def activity(self, params: Optional[TeamActivityParams] = None, **kwargs: Any) -> TeamActivityResponse:
        """The team activity log. The keys "from" and "to" are Python words: pass them in params or as **{"from": ...}."""
        return cast(TeamActivityResponse, await self._c._call("getTeamActivity", query=merge(params, **kwargs)))


class AsyncContacts(_AsyncResource):
    async def list(self, params: Optional[ContactsListParams] = None, **kwargs: Any) -> ContactsListResponse:
        return cast(ContactsListResponse, await self._c._call("getContacts", query=merge(params, **kwargs)))

    async def create(self, params: Optional[ContactsCreateParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> ContactsCreateResponse:
        return cast(ContactsCreateResponse, await self._c._call("postContacts", body=merge(params, **kwargs), idempotency_key=idempotency_key))

    async def delete(self, id: str, *, idempotency_key: Optional[str] = None) -> ContactsDeleteResponse:
        return cast(ContactsDeleteResponse, await self._c._call("deleteContactsById", {"id": id}, idempotency_key=idempotency_key))


class AsyncLabels(_AsyncResource):
    """Labels for your envelopes, private to your account or team (at most 100). Turned on per account."""

    async def list(self) -> LabelsListResponse:
        return cast(LabelsListResponse, await self._c._call("getLabels"))

    async def create(self, params: Optional[LabelsCreateParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> LabelsCreateResponse:
        return cast(LabelsCreateResponse, await self._c._call("postLabels", body=merge(params, **kwargs), idempotency_key=idempotency_key))

    async def update(self, id: str, params: Optional[LabelsUpdateParams] = None, *, idempotency_key: Optional[str] = None, **kwargs: Any) -> LabelsUpdateResponse:
        return cast(LabelsUpdateResponse, await self._c._call("patchLabelsById", {"id": id}, body=merge(params, **kwargs), idempotency_key=idempotency_key))

    async def delete(self, id: str, *, idempotency_key: Optional[str] = None) -> LabelsDeleteResponse:
        """Delete a label: it comes off every envelope; no envelope is deleted."""
        return cast(LabelsDeleteResponse, await self._c._call("deleteLabelsById", {"id": id}, idempotency_key=idempotency_key))


class AsyncBrand(_AsyncResource):
    async def get(self) -> BrandGetResponse:
        """The team's brand as signers see it (Pro)."""
        return cast(BrandGetResponse, await self._c._call("getBrand"))
