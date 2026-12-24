"""Tier-0 Deterministic Civic Registry, Verified Office Contacts, Pre-Vote Bills & Community Directory.

Design guarantees (Oct 26 Architecture + Dec 5 JZ Alignment):
  - Tier-0 deterministic rules resolve governance context, responsible offices, formal channels,
    and verified contact info BEFORE any LLM generation.
  - Every official record carries a primary source URL, retrieval date, and public-record guidance.
  - Pre-vote bills are surfaced so constituents speak BEFORE the fateful vote.
  - Community & organization discovery spans local jurisdiction -> national nonpartisan groups
    while strictly enforcing the permanent **Combined Arms** exclusion.
  - Optional live read-only connectors (Federal Register API, Open States/Plural API) fetch fresh
    items when reachable and degrade cleanly offline with honest freshness metadata.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from .privacy import is_organization_excluded

CATALOG_RETRIEVED_AT = "2026-12-05T21:00:00Z"

# ------------------------------------------------------------------
# Tier-0 Verified Jurisdiction & Authority Directory
# ------------------------------------------------------------------
JURISDICTIONS: dict[str, dict[str, Any]] = {
    "us_federal": {
        "jurisdiction_id": "us_federal",
        "name": "United States Federal Government",
        "level": "federal",
        "public_record_note": (
            "Federal agency public comments submitted via Regulations.gov become part of the public docket. "
            "Constituent phone calls, emails, and letters to Congressional offices are handled as constituent correspondence."
        ),
        "offices": [
            {
                "office_id": "us_senate_tx_1",
                "title": "U.S. Senator (Texas)",
                "body": "United States Senate",
                "phone": "(202) 224-3121",
                "phone_note": "U.S. Capitol Switchboard — ask for your Texas U.S. Senator's office",
                "mailing_address": "Office of the U.S. Senator, United States Senate, Washington, DC 20510",
                "portal_url": "https://www.senate.gov/senators/senators-contact.htm",
                "portal_type": "lookup_then_member_form",
                "portal_steps": [
                    "Select 'Texas' from the state dropdown (or click 'Find Your Senators') on Senate.gov.",
                    "Click your U.S. Senator's name or 'Contact' link to open their official Senate website.",
                    "Open their 'Contact' / 'Share Your Opinion' form, enter your street address + ZIP, and paste your Subject and Message below.",
                ],
                "formal_channel": "Phone call to D.C. or Texas district office (fastest constituent tally) or official web contact form / mailed letter.",
                "source_url": "https://www.senate.gov/senators/senators-contact.htm",
            },
            {
                "office_id": "us_house_lookup",
                "title": "U.S. Representative (Find by ZIP/Address)",
                "body": "U.S. House of Representatives",
                "phone": "(202) 224-3121",
                "phone_note": "U.S. Capitol Switchboard — give your ZIP code to connect directly to your Representative's office",
                "mailing_address": "U.S. House of Representatives, Washington, DC 20515",
                "portal_url": "https://www.house.gov/representatives/find-your-representative",
                "portal_type": "lookup_then_member_form",
                "portal_steps": [
                    "Click 'Copy My Address / ZIP' below, then enter your ZIP code (and street address if prompted) in the House.gov lookup box and click 'Look Up'.",
                    "Click your U.S. Representative's name or envelope icon to open their official House website.",
                    "Click 'Contact' or 'Email Me' on their site, verify your address, and paste your Subject and Message below.",
                ],
                "formal_channel": "Direct phone call to your district office or official House contact portal; staff tally constituent calls daily before floor votes.",
                "source_url": "https://www.house.gov/representatives/find-your-representative",
            },
            {
                "office_id": "federal_rulemaking",
                "title": "Federal Agency Public Comment Docket",
                "body": "Regulations.gov / Federal Register",
                "phone": "(877) 378-5457",
                "phone_note": "Regulations.gov Help Desk (for filing assistance; submit formal comments on docket)",
                "mailing_address": "See specific Federal Register Notice docket mailing address",
                "portal_url": "https://www.regulations.gov/",
                "portal_type": "public_locator",
                "portal_steps": [
                    "Search for the specific proposed rule title, federal agency, or Docket ID on Regulations.gov.",
                    "Click the open proposed rule notice, then click the blue 'Comment' button before the closing deadline.",
                    "Paste your Subject and Message below into the comment box (Regulations.gov comments become public docket records).",
                ],
                "formal_channel": "Formal written comment on the specific Regulations.gov Docket ID before the legal comment deadline (agencies are legally required to review docket comments).",
                "source_url": "https://www.regulations.gov/",
            },
        ],
    },
    "tx_state": {
        "jurisdiction_id": "tx_state",
        "name": "State of Texas — 90th Texas Legislature (Jan 12 – May 31, 2027)",
        "level": "state",
        "public_record_note": (
            "Testimony, witness registration, and formal committee comments submitted to the Texas Legislature "
            "become public legislative record under Texas law."
        ),
        "offices": [
            {
                "office_id": "tx_rep_lookup",
                "title": "Texas State Representative & State Senator",
                "body": "Texas Legislature (Who Represents Me)",
                "phone": "(512) 463-4630",
                "phone_note": "Texas Capitol Operator — ask to connect to your State Representative or Senator",
                "mailing_address": "Texas Capitol, P.O. Box 2910 (House) / P.O. Box 12068 (Senate), Austin, TX 78711",
                "portal_url": "https://wrm.capitol.texas.gov/",
                "portal_type": "lookup_then_member_form",
                "portal_steps": [
                    "Enter your street address + ZIP (use 'Copy My Address / ZIP' below) and click 'Go'.",
                    "Look under 'Texas House' and 'Texas Senate' for your exact State Representative and State Senator.",
                    "Click your Representative or Senator's name to open their official Texas Legislature page.",
                    "Click 'Contact' or 'Email' on their page, then paste your Subject and Message below.",
                ],
                "formal_channel": "Phone call to Capitol & district office + official Texas House Public Comment portal when a bill is set for committee hearing.",
                "source_url": "https://capitol.texas.gov/",
            },
            {
                "office_id": "tx_governor",
                "title": "Office of the Governor of Texas — Citizen Opinion Line",
                "body": "Executive Branch, State of Texas",
                "phone": "(512) 463-1782",
                "phone_note": "Information & Referral / Citizen Opinion Hotline",
                "mailing_address": "Office of the Governor, P.O. Box 12428, Austin, TX 78711-2428",
                "portal_url": "https://gov.texas.gov/contact",
                "portal_type": "direct_form",
                "portal_steps": [
                    "This opens the Governor's direct contact page — scroll down to the 'Contact the Office of the Governor' web form.",
                    "Choose 'Share an Opinion / Comment' (or the closest topic) and enter your name and address/ZIP.",
                    "Paste your Subject and Message below into the comment field and submit.",
                ],
                "formal_channel": "Opinion hotline call, written letter to P.O. Box 12428, or official contact form (especially during bill signing/veto window).",
                "source_url": "https://gov.texas.gov/contact",
            },
        ],
    },
    "tx_harris_houston": {
        "jurisdiction_id": "tx_harris_houston",
        "name": "Harris County & City of Houston, Texas",
        "level": "local",
        "public_record_note": (
            "Public comments, speaker registrations, and emails to City of Houston or Harris County officials "
            "are generally public records under the Texas Public Information Act (Tex. Gov't Code Ch. 552)."
        ),
        "offices": [
            {
                "office_id": "houston_city_council",
                "title": "Houston City Council & City Secretary (Public Speakers)",
                "body": "City of Houston",
                "phone": "(832) 393-1100",
                "phone_note": "City Secretary — Public Session speaker sign-up & council agenda inquiries",
                "mailing_address": "City Secretary, City Hall Annex, 900 Bagby St., Room P101, Houston, TX 77002",
                "portal_url": "https://www.houstontx.gov/council/",
                "portal_type": "lookup_then_member_form",
                "portal_steps": [
                    "Locate your District Council Member (or At-Large Position 1–5) on the Houston City Council directory page.",
                    "Click your Council Member's page or 'Contact' / 'Email' link.",
                    "Paste your Subject and Message below (or call the City Secretary by 3:00 PM Tuesday to register for Public Session).",
                ],
                "formal_channel": "Call City Secretary by 3:00 PM Tuesday to speak at Tuesday Public Session, email your District Council Member, or use Houston 311 for city service issues.",
                "source_url": "https://www.houstontx.gov/citysec/publicsession.html",
            },
            {
                "office_id": "harris_county_comm",
                "title": "Harris County Commissioners Court",
                "body": "Harris County Government",
                "phone": "(713) 274-1111",
                "phone_note": "Harris County Judge / Commissioners Court Administration",
                "mailing_address": "1001 Preston St., Suite 911, Houston, TX 77002",
                "portal_url": "https://appearancerequest.harriscountytx.gov/",
                "portal_type": "direct_form",
                "portal_steps": [
                    "This opens the Harris County Commissioners Court Appearance Request / public comment portal directly.",
                    "Select the upcoming Court meeting date and agenda item (or general public comment) and enter your contact info.",
                    "Paste your Subject and Message below into the comment/topic summary field and submit.",
                ],
                "formal_channel": "Register online via Harris County Appearance Request before Commissioners Court agenda votes or contact your Precinct Commissioner directly.",
                "source_url": "https://agenda.harriscountytx.gov/",
            },
            {
                "office_id": "houston_311",
                "title": "City of Houston 311 Help & Information",
                "body": "Municipal Service Requests (Roads, Water, Drainage, Code)",
                "phone": "(713) 837-0311",
                "phone_note": "Dial 311 inside Houston or (713) 837-0311 — ask for a Service Request ticket number",
                "mailing_address": "City of Houston 311, P.O. Box 1562, Houston, TX 77251",
                "portal_url": "https://www.houstontx.gov/311/",
                "portal_type": "direct_form",
                "portal_steps": [
                    "Click 'Create a Service Request' (or continue as guest) on the Houston 311 portal.",
                    "Enter the street address or intersection for the service issue (use 'Copy My Address / ZIP' below).",
                    "Paste your message details, submit, and record your 311 Service Request ticket number in Follow the Echo.",
                ],
                "formal_channel": "Open a formal 311 Service Request ticket FIRST to get a trackable case number before escalating to your Council Member.",
                "source_url": "https://www.houstontx.gov/311/",
            },
        ],
    },
    "tx_montgomery_conroe": {
        "jurisdiction_id": "tx_montgomery_conroe",
        "name": "Montgomery County & Conroe / TX-08 Corridor, Texas",
        "level": "local",
        "public_record_note": (
            "Public comment sign-ins and written communications to Montgomery County Commissioners Court or "
            "City of Conroe are subject to the Texas Public Information Act (Tex. Gov't Code Ch. 552)."
        ),
        "offices": [
            {
                "office_id": "montgomery_comm_court",
                "title": "Montgomery County Commissioners Court",
                "body": "Montgomery County, Texas",
                "phone": "(936) 539-7812",
                "phone_note": "Montgomery County Judge's Office — Commissioners Court agendas & public comment",
                "mailing_address": "501 N. Thompson St., Suite 401, Conroe, TX 77301",
                "portal_url": "https://www.mctx.org/departments/departments_a_-_c/commissioners_court/index.php",
                "portal_type": "public_locator",
                "portal_steps": [
                    "Open the posted Commissioners Court agenda or select your Precinct Commissioner from the page links.",
                    "Check the public comment sign-in rules or copy your Commissioner's official contact details.",
                    "Paste your Subject and Message below when emailing your Commissioner or County Judge.",
                ],
                "formal_channel": "Check posted 72-hour agenda notice, sign in for citizen comment before Commissioners Court convenes, and call/mail your Precinct Commissioner.",
                "source_url": "https://www.mctx.org/",
            },
            {
                "office_id": "conroe_city_council",
                "title": "City of Conroe — City Council & City Secretary",
                "body": "City of Conroe, Texas",
                "phone": "(936) 522-3010",
                "phone_note": "City Secretary — council agendas & citizen inquiry registration",
                "mailing_address": "300 W. Davis St., P.O. Box 3066, Conroe, TX 77305",
                "portal_url": "https://www.cityofconroe.org/",
                "portal_type": "public_locator",
                "portal_steps": [
                    "Open 'Government' -> 'City Council' or 'City Secretary' from the City of Conroe homepage.",
                    "Click the Mayor or your Council Member's contact link (or check the next Council agenda for Citizen Inquiries).",
                    "Paste your Subject and Message below into their contact form or email.",
                ],
                "formal_channel": "Register for Citizen Inquiries before City Council meetings, call the City Secretary, or submit a formal written letter/email to Council.",
                "source_url": "https://www.cityofconroe.org/",
            },
        ],
    },
    "school_board_local": {
        "jurisdiction_id": "school_board_local",
        "name": "Public School District & Elected School Board (Texas ISD)",
        "level": "school_district",
        "public_record_note": (
            "Public policy comments at Board meetings are public record. NEVER include private student names, "
            "IEP/special-education details, or confidential discipline records in public board comments — use the district's confidential grievance chain first."
        ),
        "offices": [
            {
                "office_id": "isd_board_trustees",
                "title": "Board of Trustees & Superintendent's Office",
                "body": "Local Independent School District (e.g., Conroe ISD, Houston ISD, Alief ISD)",
                "phone": "(936) 709-7752",
                "phone_note": "Example: Conroe ISD Admin (verify your exact ISD Board Secretary line on district website)",
                "mailing_address": "Board of Trustees, Local Independent School District Administrative Office",
                "portal_url": "https://tea.texas.gov/texas-schools/general-information/school-district-locator",
                "portal_type": "public_locator",
                "portal_steps": [
                    "Enter your street address or ZIP (use 'Copy My Address / ZIP' below) on the TEA School District Locator to confirm your ISD.",
                    "Open your ISD's website and go to 'Board of Trustees' / 'School Board' -> 'Public Comment' or 'Contact'.",
                    "Paste your Subject and Message below (never include private student names or IEP details in public comments).",
                ],
                "formal_channel": "For district policy/budget: register for Board Public Comment before the posted cutoff. For individual student issues: follow Principal -> District Admin -> Level I/II/III confidential grievance.",
                "source_url": "https://tea.texas.gov/texas-schools/general-information/school-district-locator",
            },
        ],
    },
    "private_hoa": {
        "jurisdiction_id": "private_hoa",
        "name": "Homeowners / Condominium Association (Private Community Governance)",
        "level": "private_hoa",
        "public_record_note": (
            "IMPORTANT: An HOA or Condo Association is a PRIVATE corporation, NOT a government agency. "
            "Your rights come from CC&Rs, Bylaws, and Texas Property Code Ch. 209 (not city council)."
        ),
        "offices": [
            {
                "office_id": "hoa_board_mgmt",
                "title": "HOA Board of Directors & Property Management Company",
                "body": "Private Community Association (Non-Governmental)",
                "phone": "",
                "phone_note": "Use the management company number printed on your HOA assessment statement or portal (e.g., TownSq / PayHOA)",
                "mailing_address": "HOA Board of Directors, c/o Your Registered Management Company (send formal disputes by Certified Mail, Return Receipt Requested)",
                "portal_url": "https://statutes.capitol.texas.gov/Docs/PR/htm/PR.209.htm",
                "portal_type": "public_locator",
                "portal_steps": [
                    "Note: This link opens Texas Property Code Chapter 209 (your HOA notice & hearing rights), not your HOA's private portal.",
                    "Open your HOA's resident portal (e.g., TownSq / PayHOA) or use the management address on your assessment statement.",
                    "Paste your Subject and Message below into your HOA portal message or print the Formal Letter for Certified Mail.",
                ],
                "formal_channel": "Submit formal written request/hearing demand per your CC&Rs and Texas Property Code §209.007 (keep certified-mail receipts and request a formal board hearing within 30 days).",
                "source_url": "https://statutes.capitol.texas.gov/Docs/PR/htm/PR.209.htm",
            },
        ],
    },
}

# ------------------------------------------------------------------
# Pre-Vote Active Bills & Decision Watch Catalog (Verified Public Anchors)
# ------------------------------------------------------------------
PREVOTE_BILLS_CATALOG: list[dict[str, Any]] = [
    {
        "bill_id": "TX90-PREFILE-VET-MH",
        "jurisdiction_id": "tx_state",
        "level": "state",
        "title": "90th Texas Legislature — Veterans Mental Health, Suicide Prevention & Rural Access Prefilings",
        "topics": ["veterans", "mental health", "healthcare", "suicide prevention", "va", "military"],
        "stage": "Bill Prefiling Open (Nov 9, 2026) -> 90th Regular Session Convenes Jan 12, 2027",
        "next_decision_body": "Texas House Defense & Veterans' Affairs Committee / Senate Veteran Affairs Committee",
        "next_deadline": "2027-01-12 (Session Convenes; Committee Hearings Follow)",
        "plain_language_summary": (
            "Texas legislators began prefiling bills on November 9, 2026 for the 90th Regular Session. "
            "Contacting your State Representative and State Senator BEFORE committee referrals lock in "
            "gives your lived experience maximum weight on Veteran mental health, peer support, and benefit navigation bills."
        ),
        "source_url": "https://capitol.texas.gov/",
        "source_type": "primary_official",
        "retrieved_at": CATALOG_RETRIEVED_AT,
        "uncertainty_note": "Verify exact bill numbers on Texas Legislature Online (capitol.texas.gov) as new prefiled bills post daily.",
    },
    {
        "bill_id": "US-CONG-VET-CARE",
        "jurisdiction_id": "us_federal",
        "level": "federal",
        "title": "U.S. Congress — Veterans Affairs Mental Health, Community Care & Benefits Oversight",
        "topics": ["veterans", "va", "mental health", "healthcare", "benefits", "military", "suicide prevention"],
        "stage": "Active Federal Legislative Calendar & Appropriations Oversight",
        "next_decision_body": "House & Senate Committees on Veterans' Affairs",
        "next_deadline": "Check Congress.gov committee hearing calendar before floor votes",
        "plain_language_summary": (
            "Federal VA healthcare funding, suicide-prevention grants, and community-care eligibility are decided by Congress. "
            "Calling your U.S. Representative and both U.S. Senators' offices puts your constituent tally directly on their daily whip sheet."
        ),
        "source_url": "https://www.congress.gov/",
        "source_type": "primary_official",
        "retrieved_at": CATALOG_RETRIEVED_AT,
        "uncertainty_note": "Confirm live bill status and roll-call schedule on Congress.gov before referencing a specific bill number.",
    },
    {
        "bill_id": "TX90-PREFILE-TAX-HOUSING",
        "jurisdiction_id": "tx_state",
        "level": "state",
        "title": "90th Texas Legislature — Property Tax Appraisal Caps, Homestead Relief & Housing Affordability",
        "topics": ["property tax", "housing", "taxes", "rent", "appraisal", "affordability", "zoning"],
        "stage": "Prefiling Active -> 90th Session Ways & Means / Local Government Committees",
        "next_decision_body": "Texas House Ways & Means Committee / Senate Local Government Committee",
        "next_deadline": "2027-01-12 (Session Convenes; Local Appraisal Protest Window Typically Closes May 15)",
        "plain_language_summary": (
            "Property-tax relief, homestead exemptions, and appraisal-reform bills are set during the 90th Texas Session, "
            "while individual appraisal protests go through your County Appraisal District (HCAD / MCAD)."
        ),
        "source_url": "https://capitol.texas.gov/",
        "source_type": "primary_official",
        "retrieved_at": CATALOG_RETRIEVED_AT,
        "uncertainty_note": "Distinguish statewide statutory tax rules (Texas Legislature) from your individual property valuation protest (County Appraisal District).",
    },
    {
        "bill_id": "TX90-PREFILE-EDU-SCHOOLS",
        "jurisdiction_id": "tx_state",
        "level": "state",
        "title": "90th Texas Legislature — Public School Funding, Special Education & Teacher Support",
        "topics": ["education", "schools", "school board", "teachers", "special education", "kids", "students"],
        "stage": "Prefiling Active -> House Public Education / Senate Education Committees",
        "next_decision_body": "Texas Legislature & Local ISD Board of Trustees",
        "next_deadline": "2027-01-12 (State Session) + Monthly Local ISD Board Agendas (72-hr posted notice)",
        "plain_language_summary": (
            "Per-student basic allotment funding and state curriculum rules are set by the Texas Legislature, "
            "whereas campus budgets, transportation, and local district policies are decided by your elected ISD School Board."
        ),
        "source_url": "https://capitol.texas.gov/",
        "source_type": "primary_official",
        "retrieved_at": CATALOG_RETRIEVED_AT,
        "uncertainty_note": "Confirm whether your concern is state law (Legislature) or local campus/district execution (ISD Board).",
    },
    {
        "bill_id": "TX90-PREFILE-HEALTH-REPRO",
        "jurisdiction_id": "tx_state",
        "level": "state",
        "title": "90th Texas Legislature — Healthcare Access, Maternal/Reproductive Health & Medical Cannabis",
        "topics": ["healthcare", "abortion", "reproductive", "cannabis", "marijuana", "medical", "maternal", "insurance"],
        "stage": "Prefiling Active -> House Public Health / Senate Health & Human Services",
        "next_decision_body": "Texas House Public Health Committee & Senate HHS Committee",
        "next_deadline": "2027-01-12 (90th Session Convenes)",
        "plain_language_summary": (
            "State healthcare coverage, maternal/reproductive health statutes, and Texas Compassionate Use Program (medical cannabis) "
            "expansions are decided by the Texas Legislature; federal scheduling and Medicaid rules involve Congress and HHS/DEA dockets."
        ),
        "source_url": "https://capitol.texas.gov/",
        "source_type": "primary_official",
        "retrieved_at": CATALOG_RETRIEVED_AT,
        "uncertainty_note": "Check exact prefiled bill text on Texas Legislature Online and active federal dockets on Regulations.gov.",
    },
    {
        "bill_id": "LOCAL-FLOOD-WATER-INFRA",
        "jurisdiction_id": "tx_harris_houston",
        "level": "local",
        "title": "Harris / Montgomery Local Infrastructure, Drainage, Water & Utility Rate Decisions",
        "topics": ["water", "flooding", "drainage", "roads", "potholes", "utilities", "electricity", "zoning", "data center"],
        "stage": "Rolling Local Agendas (72-Hour Texas Open Meetings Act Notice)",
        "next_decision_body": "City Council, County Commissioners Court, Municipal Utility District (MUD), or Public Utility Commission of Texas",
        "next_deadline": "72 hours prior to each posted meeting (check local agenda calendar weekly)",
        "plain_language_summary": (
            "Street repairs, drainage projects, and local ordinances are decided by City Council or County Commissioners Court, "
            "while electric/water utility rates may go through the Public Utility Commission of Texas (PUCT) or your local MUD."
        ),
        "source_url": "https://agenda.harriscountytx.gov/",
        "source_type": "primary_official",
        "retrieved_at": CATALOG_RETRIEVED_AT,
        "uncertainty_note": "Verify exact meeting agenda posting under the Texas Open Meetings Act (at least 72 hours before meeting).",
    },
    {
        "bill_id": "TX90-PREFILE-PLANT-MED",
        "jurisdiction_id": "tx_state",
        "level": "state",
        "title": "90th Texas Legislature — Plant Medicine, Medical Cannabis (TCUP) & Hemp Access Bills",
        "topics": [
            "plant medicine",
            "cannabis",
            "marijuana",
            "hemp",
            "tcup",
            "compassionate use",
            "chronic pain",
            "holistic",
            "botanical",
            "alternative medicine",
        ],
        "stage": "Prefiling Active -> House Public Health / Senate State Affairs Committees",
        "next_decision_body": "Texas State Representative & State Senator (House Public Health / Senate State Affairs)",
        "next_deadline": "2027-01-12 (90th Session Convenes; Committee Hearings Follow)",
        "plain_language_summary": (
            "Texas lawmakers decide whether to expand the Texas Compassionate Use Program (adding chronic pain, "
            "veteran access, or broader dosing) or add new restrictions on hemp-derived and botanical plant medicines."
        ),
        "what_to_watch": (
            "Watch both directions: expansion bills that add chronic pain / broader patient access (FOR plant medicine access) "
            "and restriction/ban bills on hemp or botanical products (AGAINST access) before committee votes."
        ),
        "source_url": "https://capitol.texas.gov/",
        "source_type": "primary_official",
        "retrieved_at": CATALOG_RETRIEVED_AT,
        "uncertainty_note": "Verify exact HB/SB numbers and committee hearing dates on Texas Legislature Online (capitol.texas.gov).",
    },
    {
        "bill_id": "US-FED-PLANT-MED",
        "jurisdiction_id": "us_federal",
        "level": "federal",
        "title": "Federal Cannabis Scheduling, DEA Rulemaking & Veteran Plant Medicine Access",
        "topics": [
            "plant medicine",
            "cannabis",
            "marijuana",
            "veterans",
            "chronic pain",
            "va",
            "dea",
            "rescheduling",
        ],
        "stage": "Active Federal Regulatory & Congressional Oversight",
        "next_decision_body": "U.S. Congress & DEA / HHS Federal Register Dockets",
        "next_deadline": "Check Regulations.gov open comment windows & Congress.gov calendar",
        "plain_language_summary": (
            "Federal drug scheduling and VA clinician authorization rules affect whether veterans and patients can "
            "discuss or access medical cannabis safely without risking federal benefits."
        ),
        "what_to_watch": (
            "Watch open Regulations.gov rulemaking windows and Congressional VA authorization amendments — "
            "public comments submitted before a rule finalizes are legally required to be reviewed."
        ),
        "source_url": "https://www.regulations.gov/",
        "source_type": "primary_official",
        "retrieved_at": CATALOG_RETRIEVED_AT,
        "uncertainty_note": "Confirm active docket numbers and comment closing dates directly on Regulations.gov and Congress.gov.",
    },
    {
        "bill_id": "TX90-PREFILE-ENV-WATER",
        "jurisdiction_id": "tx_state",
        "level": "state",
        "title": "90th Texas Legislature & TCEQ — Clean Air, Water Quality, Green Space & Environmental Protection",
        "topics": [
            "environment",
            "environmental",
            "clean air",
            "clean water",
            "pollution",
            "climate",
            "nature",
            "parks",
            "conservation",
            "tceq",
            "neighborhood",
        ],
        "stage": "Prefiling Active + Ongoing TCEQ Public Permit Comment Windows",
        "next_decision_body": "Texas Legislature (Natural Resources / Environmental Regulation) & TCEQ",
        "next_deadline": "2027-01-12 (State Session) + 30-day TCEQ permit public-comment windows",
        "plain_language_summary": (
            "State bills and TCEQ permitting rules set standards for neighborhood air quality, drinking water safety, "
            "industrial emissions, watershed protection, and park conservation across Texas."
        ),
        "what_to_watch": (
            "Watch bills strengthening or rolling back environmental enforcement, local water conservation funding, "
            "and nearby TCEQ industrial/waste permit applications."
        ),
        "source_url": "https://www.tceq.texas.gov/agency/decisions/participation",
        "source_type": "primary_official",
        "retrieved_at": CATALOG_RETRIEVED_AT,
        "uncertainty_note": "Verify open TCEQ permit comment deadlines for your county on tceq.texas.gov and exact bill numbers on capitol.texas.gov.",
    },
    {
        "bill_id": "TX90-PREFILE-MENTAL-HEALTH-ALL",
        "jurisdiction_id": "tx_state",
        "level": "state",
        "title": "90th Texas Legislature — Community Mental Health for All, Youth Counseling & Insurance Parity",
        "topics": [
            "mental health",
            "counseling",
            "therapy",
            "behavioral health",
            "crisis care",
            "families",
            "children",
            "youth",
            "wellness",
            "community care",
        ],
        "stage": "Prefiling Active -> House Public Health / Senate Health & Human Services",
        "next_decision_body": "Texas State Representative & State Senator (HHS / Public Health Committees)",
        "next_deadline": "2027-01-12 (90th Session Convenes)",
        "plain_language_summary": (
            "State funding for community mental health centers, school-based counselors, insurance coverage parity, "
            "and non-punitive crisis response is set in the Texas Legislature's budget and health committees."
        ),
        "what_to_watch": (
            "Watch budget appropriations for local mental health authorities, youth counseling funding, "
            "and bills expanding or narrowing mental health coverage for families."
        ),
        "source_url": "https://capitol.texas.gov/",
        "source_type": "primary_official",
        "retrieved_at": CATALOG_RETRIEVED_AT,
        "uncertainty_note": "Check exact bill numbers and committee hearing postings on Texas Legislature Online (capitol.texas.gov).",
    },
    {
        "bill_id": "TX90-PREFILE-MULTICULTURAL-ACCESS",
        "jurisdiction_id": "tx_state",
        "level": "state",
        "title": "Texas & Local Councils — Multicultural Inclusion, Language Access, Education & Civil Respect",
        "topics": [
            "multicultural",
            "multi culture",
            "cultures",
            "diversity",
            "respect",
            "inclusion",
            "language access",
            "civil rights",
            "community",
            "schools",
            "families",
        ],
        "stage": "Prefiling Active (90th Texas Session) + Local City/School Board Policies",
        "next_decision_body": "Texas Legislature, Local School Board Trustees & City Council",
        "next_deadline": "2027-01-12 (State Session) + Monthly Local Board/Council Agendas",
        "plain_language_summary": (
            "State legislation and local school/city policies shape multilingual access to public services, "
            "cultural heritage programs, anti-discrimination protections, and respectful community representation."
        ),
        "what_to_watch": (
            "Watch state education/community bills and local school board or city council agenda items "
            "affecting multilingual access, cultural programs, or civil-rights protections."
        ),
        "source_url": "https://capitol.texas.gov/",
        "source_type": "primary_official",
        "retrieved_at": CATALOG_RETRIEVED_AT,
        "uncertainty_note": "Verify exact state bill text on capitol.texas.gov and local 72-hour posted school/city agendas.",
    },
]

# ------------------------------------------------------------------
# Local-to-National Community & Organization Directory
# NOTE: Combined Arms is PERMANENTLY EXCLUDED by owner directive.
# ------------------------------------------------------------------
COMMUNITY_ORGANIZATIONS: list[dict[str, Any]] = [
    {
        "org_id": "org_vet_the_vote",
        "name": "We the Veterans & Military Families / Vet the Vote",
        "scope": "national_and_houston",
        "jurisdictions": ["us_federal", "tx_state", "tx_harris_houston", "tx_montgomery_conroe"],
        "topics": ["veterans", "elections", "civic", "democracy", "military", "poll worker"],
        "nonpartisan": True,
        "description": "National nonpartisan Veteran and military-family civic coalition with active Houston/Texas outreach and election-official partnerships.",
        "participation": "Volunteer, serve as a poll worker, join Texas/Houston Veteran civic events.",
        "url": "https://www.wetheveterans.us/",
        "contact_url": "https://www.wetheveterans.us/contact",
        "contact_email": "",
        "outreach_note": "Introduce yourself as a Veteran or community supporter and ask how to join local Houston/Texas civic outreach.",
    },
    {
        "org_id": "org_lwv_houston",
        "name": "League of Women Voters of Houston & Texas",
        "scope": "local_and_state",
        "jurisdictions": ["tx_harris_houston", "tx_montgomery_conroe", "tx_state"],
        "topics": ["elections", "voting", "civic", "healthcare", "education", "water", "environment", "transparency", "local government"],
        "nonpartisan": True,
        "description": "Nonpartisan voter education, VOTE411 guides, candidate forums, and issue-advocacy action alerts across Greater Houston and Texas.",
        "participation": "Attend forums, join issue study committees, subscribe to Texas legislative alerts.",
        "url": "https://www.lwvhouston.org/",
        "contact_url": "https://www.lwvhouston.org/contact/",
        "contact_email": "",
        "outreach_note": "Ask about nonpartisan issue study groups (healthcare, environment/water, education) or upcoming public forums.",
    },
    {
        "org_id": "org_engaged_voters",
        "name": "Engaged Voters (Houston)",
        "scope": "local",
        "jurisdictions": ["tx_harris_houston"],
        "topics": ["civic", "accountability", "local government", "elections", "community"],
        "nonpartisan": True,
        "description": "Houston-based nonpartisan nonprofit focused on post-election constituent accountability and organized engagement with elected officials.",
        "participation": "Community accountability workshops and local civic follow-through.",
        "url": "https://www.engagedvoters.org/",
        "contact_url": "https://www.engagedvoters.org/contact",
        "contact_email": "",
        "outreach_note": "Reach out to ask about constituent accountability workshops and joining local follow-through efforts.",
    },
    {
        "org_id": "org_aliefvotes",
        "name": "AliefVotes (Southwest Houston)",
        "scope": "local",
        "jurisdictions": ["tx_harris_houston", "school_board_local"],
        "topics": ["civic", "youth", "education", "multilingual", "multicultural", "community", "local government"],
        "nonpartisan": True,
        "description": "Nonpartisan Southwest Houston community organization doing multilingual civic education, local policy research, and community-government collaboration.",
        "participation": "Community workshops, multilingual voter education, local policy sessions.",
        "url": "https://www.aliefvotes.org/",
        "contact_url": "https://www.aliefvotes.org/contact",
        "contact_email": "",
        "outreach_note": "Connect regarding neighborhood workshops, multilingual civic outreach, or local school/community sessions.",
    },
    {
        "org_id": "org_popvox",
        "name": "POPVOX Foundation",
        "scope": "national",
        "jurisdictions": ["us_federal", "tx_state"],
        "topics": ["congress", "civic", "legislation", "casework", "transparency", "governance"],
        "nonpartisan": True,
        "description": "Nonpartisan civic infrastructure organization modernizing constituent engagement, congressional casework, and democratic feedback loops.",
        "participation": "Public civic-process guides, legislative modernization resources, and constituent-service playbooks.",
        "url": "https://www.popvox.org/",
        "contact_url": "https://www.popvox.org/contact",
        "contact_email": "",
        "outreach_note": "Ask about constituent-engagement resources or share feedback on civic participation tools.",
    },
    {
        "org_id": "org_veterans_campaign",
        "name": "Veterans Campaign",
        "scope": "national",
        "jurisdictions": ["us_federal", "tx_state"],
        "topics": ["veterans", "leadership", "civic", "military", "public office"],
        "nonpartisan": True,
        "description": "Strictly nonpartisan, non-ideological organization preparing Veterans for civic and public leadership without endorsing candidates.",
        "participation": "Workshops, civic leadership briefings, and Veteran public-service networks.",
        "url": "https://www.veteranscampaign.org/",
        "contact_url": "https://www.veteranscampaign.org/contact/",
        "contact_email": "",
        "outreach_note": "Inquire about nonpartisan civic leadership workshops or Veteran public-service networks.",
    },
    {
        "org_id": "org_farmer_veteran",
        "name": "Farmer Veteran Coalition (Texas Chapter)",
        "scope": "state_and_national",
        "jurisdictions": ["tx_state", "us_federal", "tx_montgomery_conroe", "tx_harris_houston"],
        "topics": ["veterans", "agriculture", "rural", "mental health", "food", "land", "trees", "environment"],
        "nonpartisan": True,
        "description": "Supports military Veterans transitioning into agriculture, rural community resilience, and USDA/state Veteran farm programs.",
        "participation": "Texas chapter network, fellowship resources, rural Veteran advocacy.",
        "url": "https://farmvetco.org/",
        "contact_url": "https://farmvetco.org/contact/",
        "contact_email": "",
        "outreach_note": "Reach out to the Texas chapter about sustainable land stewardship, Veteran networks, and agricultural programs.",
    },
    {
        "org_id": "org_ncoc",
        "name": "National Conference on Citizenship (NCoC)",
        "scope": "national",
        "jurisdictions": ["us_federal"],
        "topics": ["civic", "veterans", "research", "community", "democracy"],
        "nonpartisan": True,
        "description": "Congressionally chartered nonprofit publishing civic health indexes (including the Veterans Civic Health Index) and community civic-life research.",
        "participation": "Public civic-health datasets, state reports, and national convenings.",
        "url": "https://ncoc.org/",
        "contact_url": "https://ncoc.org/contact/",
        "contact_email": "",
        "outreach_note": "Connect around community civic-health research, state reports, and public convenings.",
    },
    {
        "org_id": "org_tx_legal_aid",
        "name": "Lone Star Legal Aid / Texas Law Help",
        "scope": "local_and_state",
        "jurisdictions": ["tx_harris_houston", "tx_montgomery_conroe", "tx_state", "private_hoa"],
        "topics": ["housing", "tenant", "hoa", "veterans", "benefits", "property tax", "disability", "legal"],
        "nonpartisan": True,
        "description": "Free civil legal information and referrals for Texas residents (including Harris & Montgomery counties) on housing, HOA, Veteran benefits, and consumer rights.",
        "participation": "Self-help guides, intake screening, and legal-aid referrals (EchoAction does not provide legal advice).",
        "url": "https://texaslawhelp.org/",
        "contact_url": "https://www.lonestarlegal.org/contact-us/",
        "contact_email": "",
        "outreach_note": "Use official legal-aid intake portals for eligibility screening on housing, HOA, benefits, or environmental justice.",
    },
    {
        "org_id": "org_bayou_preservation",
        "name": "Bayou Preservation Association (Greater Houston)",
        "scope": "local",
        "jurisdictions": ["tx_harris_houston", "tx_montgomery_conroe", "tx_state"],
        "topics": ["water", "waterways", "trees", "forests", "pesticides", "insects", "bees", "environment", "conservation", "flooding"],
        "nonpartisan": True,
        "description": "Greater Houston nonprofit dedicated to protecting local bayous, watersheds, native riparian trees, pollinators, and clean waterways through science and volunteer stewardship.",
        "participation": "Join watershed cleanups, native habitat/pollinator stewardship, or water-quality citizen science.",
        "url": "https://www.bayoupreservation.org/",
        "contact_url": "https://www.bayoupreservation.org/contact",
        "contact_email": "",
        "outreach_note": "Introduce yourself and ask how to volunteer on watershed protection, native trees, and clean-water stewardship.",
    },
    {
        "org_id": "org_nami_greater_houston",
        "name": "NAMI Greater Houston & Texas",
        "scope": "local_and_state",
        "jurisdictions": ["tx_harris_houston", "tx_montgomery_conroe", "tx_state", "us_federal"],
        "topics": ["mental health", "counseling", "families", "youth", "crisis care", "healthcare", "community"],
        "nonpartisan": True,
        "description": "Nonpartisan grassroots mental health organization offering free family support, peer education, and community mental-health advocacy across Greater Houston and Texas.",
        "participation": "Join local support/advocacy groups, share lived-experience policy priorities, or volunteer.",
        "url": "https://www.namigreaterhouston.org/",
        "contact_url": "https://www.namigreaterhouston.org/contact-us/",
        "contact_email": "",
        "outreach_note": "Ask about local mental-health advocacy tables, community education, or volunteer opportunities.",
    },
]

# ------------------------------------------------------------------
# Dec 5 Election Case Study — Anonymized Synthetic Acceptance Fixture
# ------------------------------------------------------------------
SYNTHETIC_ELECTION_FIXTURE: dict[str, Any] = {
    "election_name": "Reference Synthetic Ballot Fixture (Dec 5 Case Study — Non-Identifiable)",
    "jurisdiction_id": "tx_harris_houston",
    "ballot_order": [
        {
            "contest_id": "race_01_us_senate",
            "office_title": "United States Senator",
            "office_authority": "Votes on federal legislation, VA/defense budgets, treaties, and federal judicial confirmations.",
            "max_selections": 1,
            "candidates": ["Candidate A (Synthetic)", "Candidate B (Synthetic)", "Candidate C (Synthetic)"],
        },
        {
            "contest_id": "race_02_county_comm",
            "office_title": "County Commissioner, Precinct Reference",
            "office_authority": "Oversees county roads, flood control/drainage projects, county budget, and parks (does not set federal policy).",
            "max_selections": 1,
            "candidates": ["Candidate D (Synthetic)", "Candidate E (Synthetic)"],
        },
        {
            "contest_id": "race_03_school_board_at_large",
            "office_title": "School District Trustee — Multi-Seat (Vote for up to 2)",
            "office_authority": "Sets district-wide budget, superintendent oversight, and local school policy (cannot alter state basic allotment law).",
            "max_selections": 2,
            "candidates": ["Trustee 1 (Synthetic)", "Trustee 2 (Synthetic)", "Trustee 3 (Synthetic)"],
        },
        {
            "contest_id": "prop_01_drainage_bond",
            "office_title": "Local Proposition A — Drainage & Flood Mitigation Bond",
            "office_authority": "YES authorizes local bond borrowing for specified drainage projects; NO declines that borrowing authorization.",
            "max_selections": 1,
            "candidates": ["FOR", "AGAINST"],
        },
    ],
    "sample_official_results": [
        {
            "contest_id": "race_01_us_senate",
            "winners": ["Candidate A (Synthetic)"],
            "result_status": "certified",
            "published_at": "2026-11-18T18:00:00Z",
            "source_url": "https://www.sos.state.tx.us/elections/",
        },
        {
            "contest_id": "race_02_county_comm",
            "winners": ["Candidate D (Synthetic)"],
            "result_status": "recount_or_runoff",
            "published_at": "2026-11-10T12:00:00Z",
            "source_url": "https://www.harrisvotes.com/",
        },
        {
            "contest_id": "race_03_school_board_at_large",
            "winners": ["Trustee 1 (Synthetic)", "Trustee 3 (Synthetic)"],
            "result_status": "unofficial",
            "published_at": "2026-11-04T06:00:00Z",
            "source_url": "https://www.harrisvotes.com/",
        },
        {
            "contest_id": "prop_01_drainage_bond",
            "winners": [],
            "result_status": "unresolved",
            "published_at": "",
            "source_url": "https://www.harrisvotes.com/",
        },
    ],
}


def detect_governance_and_jurisdiction(
    *,
    concern_text: str,
    location_text: str = "",
) -> dict[str, Any]:
    """Tier-0 deterministic classifier for governance context and jurisdiction."""
    low_c = (concern_text or "").lower()
    low_loc = (location_text or "").lower()
    combined = f"{low_c} {low_loc}"

    # 1. Governance context classification
    if any(k in low_c for k in ("hoa", "homeowners association", "condo board", "cc&r", "deed restriction", "property management")):
        gov_context = "private_hoa"
        primary_jid = "private_hoa"
        secondary_jids = ["tx_state"]
        explanation = (
            "This appears to involve Private Community Governance (an HOA or Condominium Association), "
            "NOT a public government agency. City council and state legislators generally cannot intervene "
            "directly in private CC&R disputes — your procedural rights come from your association governing "
            "documents and Texas Property Code Chapter 209."
        )
    elif any(k in low_c for k in ("school board", "isd", "school district", "superintendent", "teacher", "iep", "special education", "school bus", "campus")):
        gov_context = "school_district"
        primary_jid = "school_board_local"
        secondary_jids = ["tx_state"]
        explanation = (
            "This involves a Public School District / Elected School Board. Policy, budgets, and campus operations "
            "go through your ISD administration and Board of Trustees (while per-student funding laws are set by the Texas Legislature). "
            "If this concerns an individual student, keep student details confidential via the district grievance chain rather than public board comment."
        )
    elif any(k in low_c for k in ("va ", "veterans affairs", "congress", "senator", "federal", "medicare", "social security", "epa", "fda", "dea", "regulations.gov", "federal register", "postal", "usda")):
        gov_context = "government"
        primary_jid = "us_federal"
        secondary_jids = ["tx_state"]
        explanation = (
            "This issue falls primarily under Federal authority (U.S. Congress or a Federal agency docket). "
            "Calling your U.S. Representative and both U.S. Senators — or filing a formal Regulations.gov comment "
            "when an agency rule is open — is the highest-impact channel."
        )
    elif any(k in low_c for k in ("pothole", "drainage", "flooding", "trash", "zoning", "city council", "mayor", "county commissioner", "311", "street light", "water main", "sidewalk", "park")):
        gov_context = "public_board"
        if any(k in combined for k in ("montgomery", "conroe", "woodlands", "773", "tx-08", "tx08", "precinct 0523")):
            primary_jid = "tx_montgomery_conroe"
        else:
            primary_jid = "tx_harris_houston"
        secondary_jids = ["tx_state"]
        explanation = (
            "This is a Local Municipal / County governance matter. Local councils, commissioners courts, and 311 "
            "service systems have direct authority over roads, drainage, zoning, and local ordinances — contacting "
            "a federal office first usually just causes a referral delay."
        )
    else:
        # Default to Texas State Legislature + local/federal context depending on location
        gov_context = "government"
        primary_jid = "tx_state"
        if any(k in combined for k in ("montgomery", "conroe", "woodlands", "773", "0523")):
            secondary_jids = ["tx_montgomery_conroe", "us_federal"]
        elif any(k in combined for k in ("houston", "harris", "alief", "katy", "770", "774", "775")):
            secondary_jids = ["tx_harris_houston", "us_federal"]
        else:
            secondary_jids = ["us_federal", "tx_harris_houston"]
        explanation = (
            "This issue intersects primarily with State legislative/agency authority (Texas 90th Legislature, "
            "with related federal and local touchpoints). Reaching your State Representative and State Senator "
            "before committee votes gives your voice direct weight."
        )

    primary = JURISDICTIONS[primary_jid]
    secondary = [JURISDICTIONS[j] for j in secondary_jids if j in JURISDICTIONS]

    return {
        "governance_context": gov_context,
        "primary_jurisdiction": primary,
        "secondary_jurisdictions": secondary,
        "routing_explanation": explanation,
        "public_record_note": primary["public_record_note"],
        "tier": "tier0_deterministic",
    }


def find_related_prevote_bills(
    *,
    concern_text: str,
    jurisdiction_id: str = "",
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Surface active pre-vote bills & decision windows relevant to the user's passion."""
    low = (concern_text or "").lower()
    scored: list[tuple[int, dict[str, Any]]] = []
    for bill in PREVOTE_BILLS_CATALOG:
        score = 0
        if jurisdiction_id and bill["jurisdiction_id"] == jurisdiction_id:
            score += 3
        for t in bill["topics"]:
            if t in low:
                score += 4
        # Word overlap fallback
        words = {w for w in low.replace(",", " ").replace(".", " ").split() if len(w) >= 4}
        title_low = bill["title"].lower()
        for w in words:
            if w in title_low:
                score += 1
        if score > 0:
            scored.append((score, bill))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    if not scored:
        return PREVOTE_BILLS_CATALOG[: min(2, limit)]
    return [b for _, b in scored[:limit]]


COMMUNITY_PRIVACY_NOTE = "EchoAction never shares your profile or civic case with any organization unless you choose to reach out."
COMMUNITY_WHY_INTAKE_NOTE = (
    "Why local groups sometimes ask quick intake or survey questions: Nonprofits use anonymized stats "
    "to secure grants and prove which programs actually serve families best — EchoAction itself never "
    "shares your info unless you choose to reach out."
)


def find_matching_communities(
    *,
    concern_text: str,
    jurisdiction_id: str = "",
    state_dir: Path | None = None,
    limit: int = 6,
) -> list[dict[str, Any]]:
    """Find local-to-national communities/organizations sharing the user's passion.

    Strictly enforces permanent Combined Arms exclusion and user privacy ignore list.
    """
    low = (concern_text or "").lower()
    scored: list[tuple[int, dict[str, Any]]] = []
    for org in COMMUNITY_ORGANIZATIONS:
        if is_organization_excluded(org["name"], state_dir=state_dir):
            continue
        score = 1  # Nonpartisan baseline
        if jurisdiction_id and jurisdiction_id in org["jurisdictions"]:
            score += 3
        for t in org["topics"]:
            if t in low:
                score += 4
        scored.append((score, org))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [
        {
            **org,
            "privacy_note": COMMUNITY_PRIVACY_NOTE,
            "why_intake_note": COMMUNITY_WHY_INTAKE_NOTE,
        }
        for _, org in scored[:limit]
    ]


def get_community_organization(org_id: str, *, state_dir: Path | None = None) -> dict[str, Any] | None:
    """Look up a single verified community organization while enforcing Combined Arms & privacy exclusions."""
    target = (org_id or "").strip()
    if not target or "combined_arms" in target.lower() or "combined arms" in target.lower():
        return None
    for org in COMMUNITY_ORGANIZATIONS:
        if org["org_id"] == target:
            if is_organization_excluded(org["name"], state_dir=state_dir):
                return None
            return {
                **org,
                "privacy_note": COMMUNITY_PRIVACY_NOTE,
                "why_intake_note": COMMUNITY_WHY_INTAKE_NOTE,
            }
    return None


def fetch_live_federal_register_notices(query: str, *, limit: int = 3, timeout: float = 3.0) -> dict[str, Any]:
    """Optional read-only live connector to the public Federal Register API (no API key needed)."""
    q = urllib.parse.quote((query or "veterans").strip())
    url = (
        f"https://www.federalregister.gov/api/v1/documents.json"
        f"?conditions[term]={q}&conditions[type][]=PRORULE&per_page={max(1, min(limit, 10))}"
    )
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    req = urllib.request.Request(url, headers={"User-Agent": "Roshi-EchoAction-MCP/0.1 (nonpartisan civic tool)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        items = []
        for doc in data.get("results", [])[:limit]:
            items.append(
                {
                    "bill_id": doc.get("document_number") or "",
                    "jurisdiction_id": "us_federal",
                    "level": "federal",
                    "title": doc.get("title") or "",
                    "stage": "Federal Proposed Rule (Open/Recent Docket)",
                    "next_decision_body": ", ".join(a.get("name", "") for a in doc.get("agencies", []) if a.get("name")) or "Federal Agency",
                    "next_deadline": doc.get("comments_close_on") or "See Federal Register notice",
                    "plain_language_summary": doc.get("abstract") or "Open Federal Register notice for full text.",
                    "source_url": doc.get("html_url") or "https://www.federalregister.gov/",
                    "source_type": "primary_official",
                    "retrieved_at": now,
                    "uncertainty_note": "Live Federal Register API result — verify comment deadline on Regulations.gov before filing.",
                }
            )
        return {"connector": "federal_register_api", "live": True, "retrieved_at": now, "items": items}
    except Exception as exc:
        return {
            "connector": "federal_register_api",
            "live": False,
            "retrieved_at": now,
            "error": str(exc),
            "items": [],
        }


def list_connectors_catalog() -> list[dict[str, Any]]:
    return [
        {
            "connector_id": "tier0_authority_registry",
            "name": "EchoAction Tier-0 Verified Jurisdiction & Office Directory",
            "integration_level": "local_verified_registry",
            "jurisdictions": list(JURISDICTIONS.keys()),
            "requires_api_key": False,
            "status": "active",
            "freshness": CATALOG_RETRIEVED_AT,
        },
        {
            "connector_id": "federal_register_api",
            "name": "Federal Register Public API (Proposed Rules & Comment Deadlines)",
            "integration_level": "read_only_public_api",
            "jurisdictions": ["us_federal"],
            "requires_api_key": False,
            "status": "active",
            "source_url": "https://www.federalregister.gov/developers/documentation/api/v1",
        },
        {
            "connector_id": "open_states_plural",
            "name": "Open States / Plural Legislative API (Texas 90th Session & 50 States)",
            "integration_level": "read_only_api_optional_key",
            "jurisdictions": ["tx_state", "us_federal"],
            "requires_api_key": True,
            "api_key_configured": bool(os.environ.get("OPENSTATES_API_KEY")),
            "status": "configured" if os.environ.get("OPENSTATES_API_KEY") else "ready_needs_api_key",
            "source_url": "https://open.pluralpolicy.com/",
        },
        {
            "connector_id": "tx_leg_online_deeplink",
            "name": "Texas Legislature Online (capitol.texas.gov) Official Reference & Deep Link",
            "integration_level": "authoritative_deep_link",
            "jurisdictions": ["tx_state"],
            "requires_api_key": False,
            "status": "active",
            "source_url": "https://capitol.texas.gov/",
        },
        {
            "connector_id": "harris_montgomery_agendas",
            "name": "Harris County, City of Houston & Montgomery County Public Agenda Links",
            "integration_level": "authoritative_deep_link",
            "jurisdictions": ["tx_harris_houston", "tx_montgomery_conroe"],
            "requires_api_key": False,
            "status": "active",
            "source_url": "https://agenda.harriscountytx.gov/",
        },
    ]


_US_STATE_ABBREVS: frozenset[str] = frozenset(
    {
        "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA",
        "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD",
        "MA", "MI", "MN", "MS", "MO", "MT", "NE", "NV", "NH", "NJ",
        "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA", "RI", "SC",
        "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY",
        "DC",
    }
)

_US_STATE_NAME_TO_ABBR: dict[str, str] = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR",
    "california": "CA", "colorado": "CO", "connecticut": "CT", "delaware": "DE",
    "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID",
    "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS",
    "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD",
    "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS",
    "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
    "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK",
    "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC",
    "south dakota": "SD", "tennessee": "TN", "texas": "TX", "utah": "UT",
    "vermont": "VT", "virginia": "VA", "washington": "WA", "west virginia": "WV",
    "wisconsin": "WI", "wyoming": "WY", "district of columbia": "DC",
}

_TX_LOCATION_HINTS: tuple[str, ...] = (
    "texas",
    "houston",
    "conroe",
    "montgomery county",
    "harris county",
    "the woodlands",
    "woodlands",
    "austin",
    "dallas",
    "san antonio",
    "fort worth",
    "katy",
    "alief",
    "tx-08",
    "tx08",
)

_STREET_WORD_AFTER_NUM_RE = re.compile(
    r"^\s+(?:st|street|ave|avenue|rd|road|dr|drive|blvd|boulevard|ln|lane|way|ct|court|pl|place|pkwy|parkway|hwy|highway|cir|circle|trl|trail|loop|oak|main|elm|pine)\b",
    re.IGNORECASE,
)


def _extract_zip5_from_text(text: str) -> str:
    """Extract the most likely 5-digit US ZIP code from an address or location string."""
    raw = (text or "").strip()
    if not raw:
        return ""
    after_state_or_comma = re.findall(r"(?:,\s*|\b[A-Za-z]{2}\s+)(\d{5})(?:-\d{4})?\b", raw)
    if after_state_or_comma:
        return after_state_or_comma[-1]
    matches = list(re.finditer(r"\b(\d{5})(?:-\d{4})?\b", raw))
    for m in reversed(matches):
        tail = raw[m.end() :]
        if _STREET_WORD_AFTER_NUM_RE.match(tail):
            continue
        return m.group(1)
    return ""


def _extract_state_from_text(text: str) -> str:
    """Extract a 2-letter US state abbreviation from an address or location string."""
    raw = (text or "").strip()
    if not raw:
        return ""
    # 1. Explicit uppercase 2-letter state code (e.g. "TX", "Conroe, TX 77301", "Houston TX")
    for tok in reversed(re.findall(r"\b([A-Z]{2})\b", raw)):
        if tok in _US_STATE_ABBREVS:
            return tok
    # 2. Case-insensitive state code right after a comma or right before a 5-digit ZIP
    for m in reversed(re.findall(r"(?:,\s*|\b)([A-Za-z]{2})(?=\s+\d{5}\b|\s*$)", raw)):
        cand = m.upper()
        if cand in _US_STATE_ABBREVS:
            return cand
    # 3. Full state name (longest first so "West Virginia" matches before "Virginia")
    low = raw.lower()
    for name, abbr in sorted(_US_STATE_NAME_TO_ABBR.items(), key=lambda kv: len(kv[0]), reverse=True):
        if re.search(rf"\b{re.escape(name)}\b", low):
            return abbr
    return ""


def _extract_zip_and_state(
    location_text: str = "",
    sender_address: str = "",
    *,
    jurisdiction_id: str = "",
) -> tuple[str, str]:
    """Extract `(zip5, state2)` cleanly from `sender_address` and `location_text`."""
    zip5 = _extract_zip5_from_text(sender_address) or _extract_zip5_from_text(location_text)
    state = _extract_state_from_text(sender_address) or _extract_state_from_text(location_text)

    if not state:
        combined_low = f"{sender_address} {location_text}".lower()
        if (jurisdiction_id or "").strip().lower().startswith("tx_"):
            state = "TX"
        elif any(hint in combined_low for hint in _TX_LOCATION_HINTS):
            state = "TX"
        elif zip5 and zip5.startswith("7"):
            state = "TX"
    return zip5, state


def _match_known_office(
    *,
    portal_url: str = "",
    recipient_name: str = "",
) -> dict[str, Any] | None:
    """Resolve a known Tier-0 office dictionary from a portal URL or recipient title."""
    norm_url = (portal_url or "").strip().rstrip("/").lower()
    norm_name = (recipient_name or "").strip().lower()

    if "ziplook.house.gov" in norm_url or "house.gov/representatives" in norm_url:
        for off in JURISDICTIONS["us_federal"]["offices"]:
            if off["office_id"] == "us_house_lookup":
                return off
    if "senate.gov/states/" in norm_url or "senators-contact.htm" in norm_url:
        for off in JURISDICTIONS["us_federal"]["offices"]:
            if off["office_id"] == "us_senate_tx_1":
                return off

    for jinfo in JURISDICTIONS.values():
        for off in jinfo.get("offices") or []:
            off_url = str(off.get("portal_url") or "").strip().rstrip("/").lower()
            off_title = str(off.get("title") or "").strip().lower()
            if (norm_url and off_url and (norm_url == off_url or norm_url in off_url or off_url in norm_url)) or (
                norm_name and off_title and (norm_name == off_title or off_title in norm_name)
            ):
                return off
    return None


def resolve_portal_guidance(
    office: dict[str, Any] | None = None,
    location_text: str = "",
    sender_address: str = "",
    *,
    portal_url: str = "",
    recipient_name: str = "",
    recipient_type: str = "office",
    jurisdiction_id: str = "",
) -> dict[str, Any]:
    """Resolve dynamic prefilled portal URL, prefill status, and plain-English step guidance.

    Uses saved street address or city/ZIP when official portals support URL parameters
    (U.S. House ZIP lookup and U.S. Senate state filter), and honestly explains why
    lookup-only portals like Texas Legislature (`wrm.capitol.texas.gov`) require one paste.
    """
    if (recipient_type or "").strip().lower() == "organization":
        org_label = recipient_name.strip() or "this community organization"
        base_url = (portal_url or "").strip()
        return {
            "portal_url": base_url,
            "portal_prefilled": False,
            "portal_prefill_label": "",
            "portal_type": "direct_form",
            "portal_steps": [
                f"Click 'Open Contact Page ↗' to go directly to {org_label}'s contact page.",
                "Enter your name and reply email or phone so a volunteer coordinator can respond.",
                "Paste your Subject and Message below and submit.",
            ],
            "portal_note": COMMUNITY_WHY_INTAKE_NOTE,
            "zip5": "",
            "state": "",
        }

    resolved_office = office if office is not None else _match_known_office(
        portal_url=portal_url,
        recipient_name=recipient_name,
    )
    office_id = str((resolved_office or {}).get("office_id") or "").strip().lower()
    base_url = str((resolved_office or {}).get("portal_url") or portal_url or "").strip()
    base_type = str((resolved_office or {}).get("portal_type") or "public_locator").strip()
    base_steps = list((resolved_office or {}).get("portal_steps") or [])

    zip5, state = _extract_zip_and_state(
        location_text=location_text,
        sender_address=sender_address,
        jurisdiction_id=jurisdiction_id,
    )
    if not zip5 and base_url:
        m_zip = re.search(r"[?&]ZIP=(\d{5})\b", base_url, re.IGNORECASE)
        if m_zip:
            zip5 = m_zip.group(1)
    if not state and base_url:
        m_st = re.search(r"senate\.gov/states/([A-Z]{2})/", base_url, re.IGNORECASE)
        if m_st and m_st.group(1).upper() in _US_STATE_ABBREVS:
            state = m_st.group(1).upper()

    is_us_house = (
        office_id == "us_house_lookup"
        or "us_house" in office_id
        or "house.gov/representatives" in base_url.lower()
        or "ziplook.house.gov" in base_url.lower()
    )
    is_us_senate = (
        office_id.startswith("us_senate")
        or "senate.gov/senators" in base_url.lower()
        or "senate.gov/states/" in base_url.lower()
    )

    if is_us_house:
        if zip5:
            return {
                "portal_url": f"https://ziplook.house.gov/htbin/findrep_house?ZIP={zip5}",
                "portal_prefilled": True,
                "portal_prefill_label": "✓ ZIP Pre-Filled",
                "portal_type": "lookup_then_member_form",
                "portal_steps": [
                    f"Your ZIP ({zip5}) is already filled in — look right below for your U.S. Representative's name.",
                    "Click Contact / Email on their office box.",
                    "Paste Subject and Message below!",
                ],
                "portal_note": (
                    f"We pre-filled your ZIP ({zip5}) into House.gov's official lookup link so your "
                    "U.S. Representative appears right away."
                ),
                "zip5": zip5,
                "state": state,
            }
        return {
            "portal_url": base_url or "https://www.house.gov/representatives/find-your-representative",
            "portal_prefilled": False,
            "portal_prefill_label": "",
            "portal_type": "lookup_then_member_form",
            "portal_steps": base_steps or [
                "Click 'Copy My Address / ZIP' below, then enter your ZIP code in the House.gov lookup box and click 'Look Up'.",
                "Click your U.S. Representative's name or envelope icon to open their official House website.",
                "Click 'Contact' or 'Email Me' on their site, verify your address, and paste your Subject and Message below.",
            ],
            "portal_note": (
                "Why there's a quick ZIP lookup: House.gov needs a 5-digit ZIP or street address to match "
                "your exact Congressional district — add your ZIP in Step 1/4 next time to pre-fill this link automatically."
            ),
            "zip5": "",
            "state": state,
        }

    if is_us_senate:
        if state:
            return {
                "portal_url": f"https://www.senate.gov/states/{state}/intro.htm",
                "portal_prefilled": True,
                "portal_prefill_label": "✓ State Pre-Filtered",
                "portal_type": "lookup_then_member_form",
                "portal_steps": [
                    f"You're already filtered to your state's ({state}) two U.S. Senators.",
                    "Click Contact / Website under the Senator you want to message.",
                    "Paste Subject and Message below!",
                ],
                "portal_note": (
                    f"We pre-filtered Senate.gov directly to {state} so you skip the state dropdown."
                ),
                "zip5": zip5,
                "state": state,
            }
        return {
            "portal_url": base_url or "https://www.senate.gov/senators/senators-contact.htm",
            "portal_prefilled": False,
            "portal_prefill_label": "",
            "portal_type": "lookup_then_member_form",
            "portal_steps": base_steps or [
                "Select your state from the state dropdown (or click 'Find Your Senators') on Senate.gov.",
                "Click your U.S. Senator's name or 'Contact' link to open their official Senate website.",
                "Open their 'Contact' form, enter your street address + ZIP, and paste your Subject and Message below.",
            ],
            "portal_note": (
                "Why there's a state dropdown: Each state has two U.S. Senators — add your state or ZIP to skip straight to yours."
            ),
            "zip5": zip5,
            "state": "",
        }

    if base_type == "direct_form":
        return {
            "portal_url": base_url,
            "portal_prefilled": False,
            "portal_prefill_label": "",
            "portal_type": "direct_form",
            "portal_steps": base_steps or [
                "Opens directly on the message form — no lookup maze!",
                "Enter your name and reply contact details if requested.",
                "Paste your Subject and Message below and submit.",
            ],
            "portal_note": "Opens directly on the message form — no lookup maze!",
            "zip5": zip5,
            "state": state,
        }

    if office_id == "tx_rep_lookup" or "wrm.capitol.texas.gov" in base_url.lower():
        tx_note = (
            "Why there's one quick lookup box: Texas Capitol's lookup page won't let outside apps pass your "
            "address in the link — click Copy My Address / ZIP right here first, paste it once on their page, "
            "then pick Texas House or Texas Senate -> Contact!"
        )
        return {
            "portal_url": base_url or "https://wrm.capitol.texas.gov/",
            "portal_prefilled": False,
            "portal_prefill_label": "",
            "portal_type": "lookup_then_member_form",
            "portal_steps": base_steps or [
                "Click 'Copy My Address / ZIP' below and paste it into the Texas Capitol lookup box, then click 'Go'.",
                "Look under 'Texas House' and 'Texas Senate' for your exact State Representative and State Senator.",
                "Click your Representative or Senator's name -> 'Contact' or 'Email', then paste your Subject and Message below.",
            ],
            "portal_note": tx_note,
            "zip5": zip5,
            "state": state,
        }

    if resolved_office is not None:
        note = (
            "Why there's a quick lookup: This official portal doesn't accept your address inside the link — "
            "click Copy My Address / ZIP right here first if prompted, then open Contact."
            if base_type == "lookup_then_member_form"
            else "Opens the official public directory or docket page — follow the exact clicks below."
        )
        return {
            "portal_url": base_url,
            "portal_prefilled": False,
            "portal_prefill_label": "",
            "portal_type": base_type,
            "portal_steps": base_steps,
            "portal_note": note,
            "zip5": zip5,
            "state": state,
        }

    return {
        "portal_url": base_url,
        "portal_prefilled": False,
        "portal_prefill_label": "",
        "portal_type": "public_locator",
        "portal_steps": [
            "Open the official link to locate your representative or office contact page (use 'Copy My Address / ZIP' if asked).",
            "Open their 'Contact' or 'Email' form.",
            "Paste your Subject and Message below, submit, and log your confirmation here.",
        ],
        "portal_note": "Opens the official public locator — copy your address/ZIP first if the page asks to verify your district.",
        "zip5": zip5,
        "state": state,
    }


def get_portal_guidance(
    *,
    portal_url: str = "",
    recipient_name: str = "",
    recipient_type: str = "office",
    office: dict[str, Any] | None = None,
    location_text: str = "",
    sender_address: str = "",
    jurisdiction_id: str = "",
) -> dict[str, Any]:
    """Return concrete `portal_type`, `portal_steps`, and prefilled URL guidance for a target office or org."""
    return resolve_portal_guidance(
        office=office,
        location_text=location_text,
        sender_address=sender_address,
        portal_url=portal_url,
        recipient_name=recipient_name,
        recipient_type=recipient_type,
        jurisdiction_id=jurisdiction_id,
    )


# ------------------------------------------------------------------
# Live Official Constituent Legislator Lookup (Cached, Timeout-Bounded)
# ------------------------------------------------------------------
_LEGISLATOR_CACHE_LOCK = threading.Lock()
_LEGISLATOR_CACHE: dict[tuple[str, str, str], tuple[float, dict[str, Any]]] = {}
_LEGISLATOR_CACHE_TTL_SECONDS = 1800.0
_LEGISLATOR_CACHE_MAX_ENTRIES = 256
_CIVIC_HTTP_HEADERS = {"User-Agent": "Roshi-EchoAction-MCP/0.1 (nonpartisan civic tool)"}


def clear_legislator_lookup_cache() -> None:
    """Clear the in-memory constituent legislator lookup cache."""
    with _LEGISLATOR_CACHE_LOCK:
        _LEGISLATOR_CACHE.clear()


def _strip_html_tags(fragment: str) -> str:
    txt = re.sub(r"<[^>]+>", " ", fragment or "")
    return re.sub(r"\s+", " ", html.unescape(txt)).strip()


def _format_tx_phone(area: str, number: str) -> str:
    a = re.sub(r"\D", "", area or "")
    n = re.sub(r"\D", "", number or "")
    if len(n) == 7:
        eff_area = a if len(a) == 3 else "512"
        return f"({eff_area}) {n[:3]}-{n[3:]}"
    if len(n) == 10:
        return f"({n[:3]}) {n[3:6]}-{n[6:]}"
    return ""


def _split_address_components(address: str, zip5: str = "") -> tuple[str, str]:
    """Extract `(street, city)` hints from a freeform street address for TX RWS lookup."""
    raw = (address or "").strip()
    if not raw:
        return "", ""
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    street = ""
    city = ""
    if parts:
        first = parts[0]
        if re.search(r"\d+\s+[A-Za-z]", first) and not re.fullmatch(r"\d{5}(?:-\d{4})?", first):
            street = first
            if len(parts) >= 2:
                cand_city = re.sub(r"\b[A-Za-z]{2}\s+\d{5}(?:-\d{4})?\b", "", parts[1]).strip()
                if cand_city and cand_city.upper() not in _US_STATE_ABBREVS:
                    city = cand_city
    if street and zip5:
        street = re.sub(rf"\b{re.escape(zip5)}(?:-\d{{4}})?\b", "", street).strip().rstrip(",")
    return street, city


def _parse_house_ziplook_html(html_text: str) -> list[dict[str, Any]]:
    """Parse U.S. House member cards returned by `ziplook.house.gov/htbin/findrep_house`."""
    if not html_text:
        return []
    blocks = re.findall(
        r'<div[^>]*class=["\'][^"\']*RepInfo[^"\']*["\'][^>]*>([\s\S]*?)</div>',
        html_text,
        re.IGNORECASE,
    )
    if not blocks:
        blocks = re.findall(r'<p[^>]*class=["\'][^"\']*\brep\b[^"\']*["\'][^>]*>([\s\S]*?)</p>', html_text, re.IGNORECASE)

    members: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for blk in blocks:
        link_m = re.search(
            r'<a[^>]*href=["\'](https?://[^"\']*\.house\.gov[^"\']*)["\'][^>]*>([\s\S]*?)</a>',
            blk,
            re.IGNORECASE,
        )
        if not link_m:
            continue
        official_url = html.unescape(link_m.group(1)).strip()
        name = _strip_html_tags(link_m.group(2))
        if not name or not official_url:
            continue
        plain_lines = [_strip_html_tags(seg) for seg in re.split(r"<br\s*/?>", blk, flags=re.IGNORECASE)]
        plain_lines = [ln for ln in plain_lines if ln]
        party = ""
        district = ""
        district_num = ""
        for ln in plain_lines:
            low = ln.lower()
            if low in ("republican", "democrat", "democratic", "independent", "libertarian"):
                party = ln
            elif "district" in low or "at large" in low or "delegate" in low or "resident commissioner" in low:
                district = ln
                m_num = re.search(r"\b(\d+)\b", ln)
                if m_num:
                    district_num = m_num.group(1)
        key = (name.lower(), district.lower())
        if key in seen:
            continue
        seen.add(key)
        members.append(
            {
                "chamber": "us_house",
                "name": name,
                "office": "U.S. Representative",
                "district": district or "U.S. House District",
                "district_number": district_num,
                "party": party,
                "official_url": official_url,
                "contact_url": official_url,
                "contact_hint": "Click 'Contact' or 'Email Me' on their official .house.gov site (verify ZIP/address if prompted).",
                "phone": "(202) 224-3121",
                "phone_note": f"U.S. Capitol Switchboard — ask for Rep. {name}",
                "exact_address_match": False,
                "source": "ziplook.house.gov",
            }
        )
    return members


def _parse_senate_state_html(html_text: str, state: str) -> list[dict[str, Any]]:
    """Parse U.S. Senators from `https://www.senate.gov/states/<ST>/intro.htm`."""
    if not html_text:
        return []
    blocks = re.findall(
        r'<div[^>]*class=["\'][^"\']*state-column[^"\']*["\'][^>]*>([\s\S]*?)</div>',
        html_text,
        re.IGNORECASE,
    )
    members: list[dict[str, Any]] = []
    for blk in blocks:
        name_m = re.search(
            r'<strong>\s*<a[^>]*href=["\'](https?://[^"\']*\.senate\.gov[^"\']*)["\'][^>]*>([\s\S]*?)</a>\s*(?:\(([^)]+)\))?\s*</strong>',
            blk,
            re.IGNORECASE,
        )
        if not name_m:
            continue
        official_url = html.unescape(name_m.group(1)).strip()
        name = _strip_html_tags(name_m.group(2))
        party = _strip_html_tags(name_m.group(3) or "")
        contact_m = re.search(
            r'<a[^>]*href=["\'](https?://[^"\']+)["\'][^>]*>\s*Contact\s*</a>',
            blk,
            re.IGNORECASE,
        )
        contact_url = html.unescape(contact_m.group(1)).strip() if contact_m else official_url
        phone_m = re.search(r"\(\d{3}\)\s*\d{3}-\d{4}", blk)
        phone = phone_m.group(0) if phone_m else "(202) 224-3121"
        addr_m = re.search(r"(\d+\s+[^<\n]+Senate Office Building[^<]*(?:<br\s*/?>\s*Washington[^<\n]*)?)", blk, re.IGNORECASE)
        mailing_addr = _strip_html_tags(addr_m.group(1)) if addr_m else ""
        members.append(
            {
                "chamber": "us_senate",
                "name": name,
                "office": "U.S. Senator",
                "district": f"{state} (U.S. Senate)" if state else "U.S. Senate",
                "district_number": "",
                "party": party,
                "official_url": official_url,
                "contact_url": contact_url,
                "contact_hint": "Opens Senator's direct Contact / Share Your Opinion form.",
                "phone": phone,
                "phone_note": "Washington, D.C. Senate Office",
                "mailing_address": mailing_addr,
                "exact_address_match": True,
                "source": "senate.gov",
            }
        )
    return members


def _parse_tx_rws_match_address(payload: dict[str, Any]) -> dict[str, Any]:
    """Parse Texas Legislative Council `rws.capitol.texas.gov/api/MatchAddress` JSON."""
    addr_info = payload.get("Address") if isinstance(payload.get("Address"), dict) else {}
    inner_addr = addr_info.get("address") if isinstance(addr_info.get("address"), dict) else {}
    score = int(addr_info.get("score") or 0)
    street = str(inner_addr.get("street") or "").strip()
    city = str(inner_addr.get("city") or "").strip()
    county = ""
    for attr in addr_info.get("attributes") or []:
        if isinstance(attr, dict) and str(attr.get("name") or "").lower() == "county":
            county = str(attr.get("valu") or "").strip()
            break

    exact_match = score >= 90 and bool(street)

    def _convert_members(raw_list: Any, chamber: str, office_label: str, district_prefix: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if not isinstance(raw_list, list):
            return out
        for entry in raw_list:
            if not isinstance(entry, dict):
                continue
            mem = entry.get("Member")
            if not isinstance(mem, dict):
                continue
            dist_num = str(entry.get("District") or mem.get("district") or "").strip()
            formal_name = str(mem.get("formalName") or "").strip()
            if not formal_name:
                formal_name = f"{mem.get('firstName', '')} {mem.get('lastName', '')}".strip()
            if not formal_name:
                continue
            web_url = str(mem.get("webSiteUrl") or "").strip()
            email = str(mem.get("emailAddress") or "").strip()
            dist_phone = _format_tx_phone(str(mem.get("districtAreaCode") or ""), str(mem.get("districtPhone") or ""))
            cap_phone = _format_tx_phone("512", str(mem.get("capitolPhone") or ""))
            poly_status = str(entry.get("PolyStatus") or mem.get("polygonStatus") or "").strip()
            out.append(
                {
                    "chamber": chamber,
                    "name": formal_name,
                    "office": office_label,
                    "district": f"{district_prefix} {dist_num}".strip(),
                    "district_number": dist_num,
                    "party": "",
                    "official_url": web_url or "https://wrm.capitol.texas.gov/",
                    "contact_url": web_url or "https://wrm.capitol.texas.gov/",
                    "contact_hint": "Opens member's official Texas Legislature page with Contact & Capitol/District office info.",
                    "email": email,
                    "phone": dist_phone or cap_phone or "(512) 463-4630",
                    "capitol_phone": cap_phone,
                    "district_phone": dist_phone,
                    "phone_note": "District office" if dist_phone else ("Capitol office" if cap_phone else "Texas Capitol Operator"),
                    "poly_status": poly_status,
                    "exact_address_match": exact_match and len(raw_list) == 1,
                    "source": "rws.capitol.texas.gov",
                }
            )
        return out

    tx_house = _convert_members(payload.get("House"), "tx_house", "Texas State Representative", "TX House District")
    tx_senate = _convert_members(payload.get("Senate"), "tx_senate", "Texas State Senator", "TX Senate District")
    us_congress_districts: list[str] = []
    for c_entry in payload.get("Congress") or []:
        if isinstance(c_entry, dict) and c_entry.get("District") is not None:
            us_congress_districts.append(str(c_entry["District"]).strip())

    return {
        "score": score,
        "exact_match": exact_match,
        "city": city,
        "county": county,
        "house_members": tx_house,
        "senate_members": tx_senate,
        "us_congress_districts": us_congress_districts,
    }


def _fetch_text_url(url: str, *, timeout: float) -> str:
    req = urllib.request.Request(url, headers=_CIVIC_HTTP_HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def lookup_constituent_legislators(
    zip_code: str = "",
    address: str = "",
    state: str = "",
    *,
    location_text: str = "",
    timeout: float = 4.0,
    use_cache: bool = True,
) -> dict[str, Any]:
    """Resolve real U.S. House, U.S. Senate, and Texas Legislature representatives by ZIP/address/state.

    Bounded by ``timeout`` per official endpoint, cached in-memory by ``(zip5, address_hash, state)``,
    and degrades cleanly to deterministic fallback links when offline or unreachable.
    """
    eff_loc = (location_text or zip_code or "").strip()
    eff_addr = (address or "").strip()
    zip5, inferred_state = _extract_zip_and_state(location_text=eff_loc, sender_address=eff_addr)
    if not zip5 and zip_code:
        zip5 = _extract_zip5_from_text(zip_code)

    explicit_state = (state or "").strip().upper()
    if explicit_state and explicit_state not in _US_STATE_ABBREVS:
        explicit_state = _US_STATE_NAME_TO_ABBR.get(explicit_state.lower(), "")
    eff_state = explicit_state or inferred_state

    norm_addr = re.sub(r"\s+", " ", eff_addr.lower()).strip()
    address_hash = hashlib.sha256(norm_addr.encode("utf-8")).hexdigest()[:16] if norm_addr else ""
    cache_key = (zip5, address_hash, eff_state)
    now_mono = time.monotonic()

    if use_cache and any(cache_key):
        with _LEGISLATOR_CACHE_LOCK:
            hit = _LEGISLATOR_CACHE.get(cache_key)
            if hit and (now_mono - hit[0]) < _LEGISLATOR_CACHE_TTL_SECONDS:
                cached_copy = json.loads(json.dumps(hit[1]))
                cached_copy["cached"] = True
                return cached_copy

    now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
    house_lookup_url = (
        f"https://ziplook.house.gov/htbin/findrep_house?ZIP={zip5}"
        if zip5
        else "https://www.house.gov/representatives/find-your-representative"
    )
    senate_lookup_url = (
        f"https://www.senate.gov/states/{eff_state}/intro.htm"
        if eff_state and eff_state != "DC"
        else "https://www.senate.gov/senators/senators-contact.htm"
    )

    def _fetch_us_house() -> dict[str, Any]:
        if not zip5:
            return {
                "live": False,
                "multi_district": False,
                "lookup_url": house_lookup_url,
                "phone_fallback": "(202) 224-3121",
                "error": "No 5-digit ZIP code provided.",
                "members": [],
            }
        try:
            body = _fetch_text_url(house_lookup_url, timeout=timeout)
            members = _parse_house_ziplook_html(body)
            return {
                "live": bool(members),
                "multi_district": len(members) > 1,
                "lookup_url": house_lookup_url,
                "phone_fallback": "(202) 224-3121",
                "error": "" if members else "No U.S. House members parsed for this ZIP.",
                "members": members,
            }
        except Exception as exc:
            return {
                "live": False,
                "multi_district": False,
                "lookup_url": house_lookup_url,
                "phone_fallback": "(202) 224-3121",
                "error": str(exc),
                "members": [],
            }

    def _fetch_us_senate() -> dict[str, Any]:
        if not eff_state or eff_state == "DC":
            return {
                "live": False,
                "lookup_url": senate_lookup_url,
                "phone_fallback": "(202) 224-3121",
                "error": "U.S. state required for Senate lookup." if not eff_state else "D.C. has no U.S. Senators.",
                "members": [],
            }
        try:
            body = _fetch_text_url(senate_lookup_url, timeout=timeout)
            members = _parse_senate_state_html(body, eff_state)
            return {
                "live": bool(members),
                "lookup_url": senate_lookup_url,
                "phone_fallback": "(202) 224-3121",
                "error": "" if members else f"No U.S. Senators parsed for {eff_state}.",
                "members": members,
            }
        except Exception as exc:
            return {
                "live": False,
                "lookup_url": senate_lookup_url,
                "phone_fallback": "(202) 224-3121",
                "error": str(exc),
                "members": [],
            }

    tx_governor = {
        "chamber": "tx_governor",
        "name": "Office of the Governor of Texas",
        "office": "Governor of Texas",
        "district": "Statewide (Texas)",
        "district_number": "",
        "party": "",
        "official_url": "https://gov.texas.gov/contact",
        "contact_url": "https://gov.texas.gov/contact",
        "contact_hint": "Direct Citizen Opinion & Contact form for the Governor of Texas.",
        "phone": "(512) 463-1782",
        "phone_note": "Citizen Opinion Hotline",
        "exact_address_match": True,
        "source": "gov.texas.gov",
    }

    def _fetch_tx_legislature() -> dict[str, Any]:
        if eff_state != "TX":
            return {
                "applicable": False,
                "live": False,
                "multi_district": False,
                "exact_match": False,
                "lookup_url": "https://wrm.capitol.texas.gov/",
                "phone_fallback": "(512) 463-4630",
                "error": "",
                "city": "",
                "county": "",
                "house_members": [],
                "senate_members": [],
                "us_congress_districts": [],
                "governor": None,
            }
        street, city = _split_address_components(eff_addr, zip5=zip5)
        if not zip5 and not street:
            return {
                "applicable": True,
                "live": False,
                "multi_district": False,
                "exact_match": False,
                "lookup_url": "https://wrm.capitol.texas.gov/",
                "phone_fallback": "(512) 463-4630",
                "error": "Enter a Texas ZIP code or street address to resolve your TX House & Senate members.",
                "city": "",
                "county": "",
                "house_members": [],
                "senate_members": [],
                "us_congress_districts": [],
                "governor": tx_governor,
            }
        params: dict[str, str] = {"DistType": "A"}
        if street:
            params["Address"] = street
        if city:
            params["City"] = city
        if zip5:
            params["Zip"] = zip5
        rws_url = "https://rws.capitol.texas.gov/api/MatchAddress?" + urllib.parse.urlencode(params)
        try:
            body = _fetch_text_url(rws_url, timeout=timeout)
            parsed = _parse_tx_rws_match_address(json.loads(body))
            h_mems = parsed["house_members"]
            s_mems = parsed["senate_members"]
            return {
                "applicable": True,
                "live": bool(h_mems or s_mems),
                "multi_district": len(h_mems) > 1 or len(s_mems) > 1,
                "exact_match": parsed["exact_match"],
                "lookup_url": "https://wrm.capitol.texas.gov/",
                "phone_fallback": "(512) 463-4630",
                "error": "" if (h_mems or s_mems) else "Texas Capitol RWS returned no district members for this query.",
                "city": parsed["city"],
                "county": parsed["county"],
                "house_members": h_mems,
                "senate_members": s_mems,
                "us_congress_districts": parsed["us_congress_districts"],
                "governor": tx_governor,
            }
        except Exception as exc:
            return {
                "applicable": True,
                "live": False,
                "multi_district": False,
                "exact_match": False,
                "lookup_url": "https://wrm.capitol.texas.gov/",
                "phone_fallback": "(512) 463-4630",
                "error": str(exc),
                "city": "",
                "county": "",
                "house_members": [],
                "senate_members": [],
                "us_congress_districts": [],
                "governor": tx_governor,
            }

    with ThreadPoolExecutor(max_workers=3) as pool:
        fut_house = pool.submit(_fetch_us_house)
        fut_senate = pool.submit(_fetch_us_senate)
        fut_tx = pool.submit(_fetch_tx_legislature)
        us_house = fut_house.result()
        us_senate = fut_senate.result()
        tx_leg = fut_tx.result()

    # Cross-annotate exact U.S. House match if TX RWS geocoded the street address to 1 Congressional district
    tx_cong = tx_leg.get("us_congress_districts") or []
    if tx_leg.get("exact_match") and len(tx_cong) == 1 and us_house["members"]:
        target_dist = tx_cong[0]
        matched_house = [m for m in us_house["members"] if m.get("district_number") == target_dist]
        if matched_house:
            for m in matched_house:
                m["exact_address_match"] = True
            us_house["members"] = matched_house
            us_house["multi_district"] = False

    flat_members: list[dict[str, Any]] = []
    flat_members.extend(us_house["members"])
    flat_members.extend(us_senate["members"])
    if tx_leg["applicable"]:
        flat_members.extend(tx_leg["house_members"])
        flat_members.extend(tx_leg["senate_members"])
        if tx_leg.get("governor"):
            flat_members.append(tx_leg["governor"])

    any_live = bool(us_house["live"] or us_senate["live"] or tx_leg["live"])
    if tx_leg.get("exact_match"):
        address_precision = "exact_address"
    elif zip5:
        address_precision = "zip_overlap"
    elif eff_state:
        address_precision = "state_only"
    else:
        address_precision = "none"

    multi_district = bool(us_house["multi_district"] or tx_leg["multi_district"])
    notes: list[str] = []
    if not zip5 and not eff_state:
        notes.append("Enter a 5-digit ZIP code or street address to resolve your specific representatives.")
    else:
        if multi_district and address_precision != "exact_address":
            notes.append(
                f"ZIP {zip5} spans multiple legislative districts — all matching districts are shown below. "
                "Add your street address in Step 4 or Profile to narrow to your exact single district."
            )
        if not any_live:
            notes.append(
                "Live directory lookup could not reach official servers right now — use the direct official portal links and switchboard numbers below."
            )

    result: dict[str, Any] = {
        "zip5": zip5,
        "state": eff_state,
        "city": tx_leg.get("city") or "",
        "county": tx_leg.get("county") or "",
        "address_precision": address_precision,
        "multi_district": multi_district,
        "live": any_live,
        "cached": False,
        "retrieved_at": now_iso,
        "us_house": us_house,
        "us_senate": us_senate,
        "tx_legislature": tx_leg,
        "members": flat_members,
        "fallback_note": " ".join(notes),
    }

    if use_cache and any_live and any(cache_key):
        with _LEGISLATOR_CACHE_LOCK:
            if len(_LEGISLATOR_CACHE) >= _LEGISLATOR_CACHE_MAX_ENTRIES:
                oldest_k = min(_LEGISLATOR_CACHE.items(), key=lambda kv: kv[1][0])[0]
                _LEGISLATOR_CACHE.pop(oldest_k, None)
            _LEGISLATOR_CACHE[cache_key] = (now_mono, json.loads(json.dumps(result)))

    return result
