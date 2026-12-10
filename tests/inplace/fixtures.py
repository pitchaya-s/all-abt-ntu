"""Synthetic responses shaped like the ones InPlace's student APIs return."""

import base64
import json
import time


def guid(number: int) -> str:
    return f"00000000-0000-4000-8000-{number:012d}"


def token(name: str, lifetime: float = 3600) -> str:
    """A token shaped like a JWT, with only an expiry claim."""
    claims = json.dumps({"exp": int(time.time() + lifetime)}).encode()
    body = base64.urlsafe_b64encode(claims).decode().rstrip("=")
    return f"header.{body}.{name}"


TYPE = guid(900)
TUESDAY = guid(901)
REGION = guid(902)


def opportunity(number, **changes):
    item = {
        "opportunityId": guid(number),
        "opportunityName": f"CL0000-Example Centre-Programme {number}",
        "opportunityCampaignName": "",
        "opportunityType": "Volunteering Opportunity",
        "opportunityTypeId": TYPE,
        "isNew": False,
        "isShortlisted": False,
        "applicationStatus": None,
        "applicationStatusId": None,
        "startDate": "2027-02-09T00:00:00",
        "endDate": "2027-10-31T23:59:00",
        "experienceDurations": [{"durationType": "Hour", "duration": 40.0}],
        "agencyName": "Example Care Centre",
        "agencyAddress": "",
        "candidateCanApply": False,
        "applicationStartDate": "2020-01-01T09:00:00",
        "applicationEndDate": "2099-12-31T23:59:00",
        "displayAgencyAnonymous": False,
        "places": 6,
        "availablePlaces": 5,
        "applicationCount": 1,
        "salaryAmountMin": None,
        "salaryAmountMax": None,
        "salaryCurrency": None,
        "salaryPeriod": None,
    }
    item.update(changes)
    return item


OPPORTUNITIES = [
    opportunity(1, isNew=True, applicationStatus="Viewed", applicationStatusId=1),
    opportunity(
        2,
        startDate="2026-06-01T00:00:00",
        applicationStartDate="2099-01-01T09:00:00",
    ),
    opportunity(3, applicationEndDate="2020-06-01T23:59:00"),
    opportunity(
        4,
        displayAgencyAnonymous=True,
        salaryAmountMin=1000.0,
        salaryAmountMax=1500.0,
        salaryCurrency="SGD",
        salaryPeriod="Month",
        experienceDurations=[{"durationType": "DAY", "duration": 1.0}],
    ),
]

COUNTS = {
    "opportunityTypeCounts": [
        {
            "totalCount": 4,
            "newCount": 1,
            "opportunityTypeId": TYPE,
            "opportunityType": "Volunteering Opportunity",
        }
    ],
    "totalCount": 4,
    "totalNewCount": 1,
    "shortListCount": 0,
}

KEYWORDS = [
    {"keyWordId": TUESDAY, "description": "Day: Tuesday"},
    {"keyWordId": REGION, "description": "Region: Central"},
]

DETAIL = {
    "opportunityId": guid(1),
    "title": "CL0000-Example Centre-Programme 1",
    "description": "Requirements:\r\n\r\n\r\n\r\nAttire:  T-shirt.\r\nService Schedule: Every Tuesday",
    "keywords": [
        {"keywordId": TUESDAY, "description": "Day: Tuesday"},
        {"keywordId": REGION, "description": "Region: Central"},
    ],
    "opportunityType": "Volunteering Opportunity",
    "agencyName": "Example Care Centre",
    "experiences": [{"experienceId": 1, "experienceDescription": "CL0000"}],
    "durationType": "Hours",
    "duration": 40.0,
    "placesAvailable": 6,
    "displayPlacesAvailable": True,
    "canApply": False,
    "canWithdraw": False,
    "applicationInstructions": "<p>Bring <b>water</b>.</p><p>Arrive early.</p>",
    "applicationRequirements": None,
    "applicationStatusId": 3,
    "attachments": [{"documentId": guid(50), "documentName": "Schedule.pdf"}],
    "contacts": [
        {
            "name": "Example Office",
            "title": None,
            "email": "office@example.edu",
            "phone": None,
            "isSupervisor": False,
        },
        {"name": None, "title": None, "email": None, "phone": None},
    ],
    "coordinators": [],
    "startDate": "2027-02-09T00:00:00",
    "endDate": "2027-10-31T23:59:00",
    "applicationStartDate": "2026-12-14T09:00:00",
    "applicationEndDate": "2026-12-18T23:59:00",
    "experienceDurations": [
        {"durationType": "HOUR", "duration": 40.0, "experienceName": ""}
    ],
    "maxApplicationsReached": False,
    "applicationsLimitReached": False,
    "applicationsNotYetOpen": True,
    "salaryDisplayToCandidates": False,
    "salaryAmountMin": 10.0,
    "displayAgencyAnonymous": False,
    "allowTeamApplicationsOnly": False,
}

REQUIREMENTS = {
    "totalHoursRequired": 136.0,
    "totalHoursCompleted": 0.0,
    "totalHoursAllocated": 0.0,
    "totalHoursRemaining": 136.0,
    "unitOfMeasureType": "HOUR",
    "experienceRequirements": [
        {
            "requirementGroupName": "Example Requirement",
            "placements": [],
            "requirements": [
                {
                    "requiredDuration": "40 - 60 Hours",
                    "requiredExperiences": ["10000", "10001"],
                    "durationMin": 40.0,
                    "durationMax": 60.0,
                    "durationType": "HOUR",
                    "isCumulative": False,
                }
            ],
            "percentageHoursLogged": 0,
            "percentageAllocated": 0,
        }
    ],
}

TODOS = [
    {
        "description": "Information required for  Example Request  : details",
        "toDoItemTypeDescription": "RequiredDataForExtendedAttribute",
        "closeDate": None,
        "submittedOn": None,
        "hasBeenActioned": False,
        "prerequisiteDueDate": "0001-01-01T00:00:00",
    }
]


def documents(*items, total=None):
    return {
        "total": len(items) if total is None else total,
        "pageIndex": 0,
        "items": list(items),
    }


def document(template=None, document_id=None, **changes):
    item = {
        "title": "Example Placement Letter",
        "fileName": "Example Placement Letter.doc",
        "source": "Example Letter",
        "lastViewed": "2026-12-10T19:39:30.3481",
        "uploadDate": "2024-12-09T07:38:18.08",
        "documentId": document_id,
        "documentTemplateId": template,
        "documentTypeId": 3,
        "documentStatus": 1,
    }
    item.update(changes)
    return item


CALENDAR = {
    "events": [
        {
            "title": "Later visit",
            "start": "2027-01-05T10:00:00",
            "end": "2027-01-05T12:00:00",
            "eventTypeEnum": 2,
            "hostTitle": "Example Office",
            "location": "Room 1",
            "isAllDay": False,
        },
        {
            "title": "Placement day",
            "start": "2027-01-04T00:00:00",
            "end": "2027-01-04T23:59:00",
            "eventTypeEnum": 0,
            "isAllDay": True,
            "placementToolTipModel": {
                "allocationGroupName": "Example Group",
                "placementStatus": "Confirmed",
            },
        },
    ],
    "timezone": "Singapore Standard Time",
    "academicYears": [2026, 2027],
    "subscribeData": "calendar-subscription-secret",
}
