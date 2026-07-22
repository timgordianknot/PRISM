"""Domain value objects and enumerations for FinCRM."""

from __future__ import annotations

from enum import Enum


class Category(str, Enum):
    REVENUE = "Revenue"
    OPERATIONS = "Operations"
    INFRASTRUCTURE = "Infrastructure"
    SOFTWARE = "Software"
    OTHER = "Other"


class ContactStatus(str, Enum):
    PROSPECT = "Prospect"
    ACTIVE = "Active"
    DORMANT = "Dormant"


class DealStage(str, Enum):
    DISCOVERY = "Discovery"
    PROPOSAL = "Proposal"
    NEGOTIATION = "Negotiation"
    WON = "Won"
    LOST = "Lost"


class Priority(str, Enum):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"
