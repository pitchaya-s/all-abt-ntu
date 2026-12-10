"""Synthetic responses shaped like the ones SharePoint returns for the intranet."""

import json

HOST = "https://entuedu.sharepoint.com"

# A page whose body is a JSON array of controls, as pages made in the modern editor are.
CANVAS_JSON = json.dumps(
    [
        {"controlType": 0, "pageSettingsSlice": {}},
        {
            "controlType": 3,
            "webPartData": {
                "title": "Banner",
                "serverProcessedContent": {
                    "htmlStrings": {},
                    "searchablePlainTexts": {},
                    "imageSources": {"imageSource": "/sites/Student/SiteAssets/b.jpg"},
                    "links": {},
                },
            },
        },
        {
            "controlType": 3,
            "webPartData": {
                "title": "Quick links",
                "serverProcessedContent": {
                    "htmlStrings": {},
                    "searchablePlainTexts": {
                        "title": "Popular Shortcuts",
                        "items[0].title": "Degree Audit",
                        "items[1].title": "Course Registration",
                        "items[2].title": "Titled but unlinked",
                    },
                    "links": {
                        "baseUrl": "/sites/Student",
                        "items[0].sourceItem.url": "https://wish.example.edu/degree-audit",
                        "items[1].sourceItem.url": "/:u:/r/sites/Student/dept/sasd/oas/SitePages/Course%20Registration/main.aspx",
                    },
                },
            },
        },
        {
            "controlType": 4,
            "innerHTML": '<h2>Key services</h2><p>Plan your <a href="/sites/Student/SitePages/Library.aspx">library</a> visit.</p>'
            "<ul><li>First</li><li>Second</li></ul><script>alert(1)</script>",
        },
    ]
)

# The same kind of content in the older format: HTML with the web part's data in an attribute.
CANVAS_HTML = (
    '<div data-sp-canvascontrol="" data-sp-canvasdataversion="1.0">'
    '<div data-sp-rte=""><h1>Course Registration</h1>'
    "<p>Register in the <b>period</b>\u200b below.</p>"
    "<table><tr><th>Who</th><th>When</th></tr><tr><td>UG</td><td>7 Dec</td></tr></table></div></div>"
    '<div data-sp-canvascontrol="">'
    '<div data-sp-webpart="" data-sp-webpartdata=\''
    + json.dumps(
        {
            "title": "Quick links",
            "serverProcessedContent": {
                "searchablePlainTexts": {"items[0].title": "Registration Schedule"},
                "links": {
                    "items[0].sourceItem.url": "/sites/Student/dept/sasd/oas/SitePages/schedule.aspx"
                },
            },
        }
    )
    + "'><div>Registration Schedule</div></div></div>"
)


def search_response(rows, total=None):
    return {
        "PrimaryQueryResult": {
            "RelevantResults": {
                "TotalRows": total if total is not None else len(rows),
                "TotalRowsIncludingDuplicates": total
                if total is not None
                else len(rows),
                "Table": {
                    "Rows": [
                        {
                            "Cells": [
                                {"Key": k, "Value": v, "ValueType": "Edm.String"}
                                for k, v in row.items()
                            ]
                        }
                        for row in rows
                    ]
                },
            },
            "RefinementResults": {
                "Refiners": [
                    {
                        "Name": "FileType",
                        "Entries": [
                            {"RefinementName": "pdf", "RefinementCount": "40"},
                            {"RefinementName": "aspx", "RefinementCount": "12"},
                        ],
                    }
                ]
            },
        }
    }


def hit(path, title="A page", contentclass="STS_ListItem_WebPageLibrary", **extra):
    return {
        "Title": title,
        "Path": HOST + path,
        "FileType": "aspx",
        "LastModifiedTime": "2026-11-27T01:47:25.0000000Z",
        "SiteTitle": "Office of Academic Services (OAS)",
        "HitHighlightedSummary": "Register <c0>for</c0> courses<ddd/> now",
        "contentclass": contentclass,
        **extra,
    }


ESERVICES = {
    "value": [
        {
            "ID": 1,
            "field_1": ["Academic Matters"],
            "field_2": "Degree Audit_UG",
            "field_3": "<p>Academic record\u200b</p>",
            "field_4": " https://wish.example.edu/audit ",
            "field_5": ["CCDS", "EEE"],
            "field_6": ["OAS"],
            "Keywords": "DARS graduation",
        },
        {
            "ID": 2,
            "field_1": ["Library"],
            "field_2": "Library Account",
            "field_3": None,
            "field_4": None,
            "field_5": ["CCDS"],
            "field_6": ["Library"],
            "Keywords": None,
        },
        {
            "ID": 3,
            "field_1": [],
            "field_2": "",
            "field_3": None,
            "field_4": None,
            "field_5": None,
            "field_6": None,
        },
    ]
}
