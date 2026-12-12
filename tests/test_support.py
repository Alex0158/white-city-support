"""Fictional conversations and abbreviated public page layouts with synthetic data."""
import unittest
from unittest.mock import patch

import httpx

from conversation import Conversation


SERVICE = "https://parkvieww12.co.uk/services/social-prescribing/"
CONTACT = "https://parkvieww12.co.uk/contact-us/"
CQC = "https://www.cqc.org.uk/location/1-4445962348"


def support_pages():
    return {
        SERVICE: """<title>Social prescribing – Parkview Practice (Dr Hasan &amp; Associates)</title>
        <div class="entry-content">Our social prescribing link workers help patients
        who feel lonely or isolated. Patients can refer themselves.</div>""",
        CONTACT: """<title>Contact us – Parkview Practice (Dr Hasan &amp; Associates)</title>
        <div class="entry-content">Reception: 02079460001 Cranston Court
        56 Bloemfontein Road London W12 7FG White City Station</div>""",
        CQC: """<h1 class="service-header__title">Parkview Practice</h1>
        <div class="service-header__provided-by"><a>Dr Samia Hasan</a></div>
        <div class="service-header__contact-info--address">
        Cranston Court, 56 Bloemfontein Road, London, W12 7FG</div>
        <div class="service-header__overall-rating">Overall : Good read more</div>
        <div class="location-overview-meta">Report published: 2 May 2022</div>
        <div class="service-overview-meta">Latest review: 9 May 2024</div>
        <li class="rating"><b class="rating__title">Working age people (including students)</b>
        <span class="rating__value">Requires improvement</span></li>
        <li class="rating"><b class="rating__title">People experiencing poor mental health</b>
        <span class="rating__value">Good</span></li>""",
    }


class SupportTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.pages = support_pages()
        transport = httpx.MockTransport(lambda req: httpx.Response(200, text=self.pages[str(req.url)]))
        self.enterContext(patch.object(httpx.AsyncHTTPTransport, "handle_async_request",
                                       transport.handle_async_request))
        self.chat = Conversation()

    async def test_support_uses_live_clinic_evidence_and_official_reception(self):
        answer = await self.chat.reply("Find local human support in White City with an independent rating.")
        for fact in ("Parkview Practice", "020 7946 0001", "self-refer", "link worker", "clinic",
                     "2 May 2022", "9 May 2024", "Requires improvement", "Good", SERVICE, CONTACT, CQC):
            self.assertIn(fact, answer)

    async def test_does_not_substitute_a_link_worker_for_a_therapist(self):
        answer = await self.chat.reply("Find a therapist in White City")
        self.assertIn("No match", answer)
        self.assertIn("https://www.nhs.uk/", answer)
        self.assertNotIn("020 7946", answer)

    async def test_budget_followup_requires_a_verified_price(self):
        await self.chat.reply("Find rated support in White City", sender="demo", session="one")
        answer = await self.chat.reply("What about under £15?", sender="demo", session="one")
        self.assertIn("No match", answer)
        self.assertIn("fees", answer)
        self.assertNotIn("020 7946", answer)

    async def test_a_mixed_practice_rating_cannot_meet_highly_rated_request(self):
        answer = await self.chat.reply("Find highly rated support in White City")
        self.assertIn("No match", answer)
        self.assertIn("Requires improvement", answer)
        self.assertNotIn("020 7946", answer)

    async def test_non_patient_access_must_be_confirmed_if_required(self):
        answer = await self.chat.reply("Find rated support in White City without GP registration")
        self.assertIn("No match", answer)
        self.assertIn("eligibility", answer)
        self.assertNotIn("020 7946", answer)

    async def test_outside_coverage_gets_finder_without_a_white_city_recommendation(self):
        answer = await self.chat.reply("Find rated support in Guildford")
        self.assertIn("cover", answer)
        self.assertIn("https://www.nhs.uk/", answer)
        self.assertNotIn("020 7946", answer)
