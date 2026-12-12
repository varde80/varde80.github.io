#!/usr/bin/env python3
"""
CV Generator for AIMAP Lab Website
Generates professional bilingual (English/Korean) PDF CVs with modern design.
"""

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from reportlab.lib.pagesizes import A4

from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.lib.colors import HexColor, white, black
from reportlab.platypus import PageBreak
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    HRFlowable, Flowable, Image
)
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_RIGHT, TA_JUSTIFY
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

# ---------------------------------------------------------------------------
# Korean fonts
# ---------------------------------------------------------------------------
# Two registrations are needed:
#  - 'KoreanFont' (single weight): used by the English CV for parenthesized
#    Korean project titles.
#  - 'KFont'/'KFont-Bold' family: used by the Korean CV body, which needs a
#    true bold weight. NanumSquareNeo renders both Hangul and Latin well;
#    falls back to NanumGothic, then the single-weight KoreanFont, then
#    Helvetica.
KOREAN_FONT_PATHS = [
    "/System/Library/Fonts/AppleSDGothicNeo.ttc",  # macOS
    "/System/Library/Fonts/Supplemental/AppleGothic.ttf",  # macOS alternative
    "/Library/Fonts/NanumGothic.ttf",  # If installed
    "C:/Windows/Fonts/malgun.ttf",  # Windows
]

HOME = os.path.expanduser("~")
KFONT_CANDIDATES = [
    (HOME + "/Library/Fonts/NanumSquareNeo-bRg.ttf", HOME + "/Library/Fonts/NanumSquareNeo-cBd.ttf"),
    ("/Library/Fonts/NanumSquareNeo-bRg.ttf", "/Library/Fonts/NanumSquareNeo-cBd.ttf"),
    ("/Library/Fonts/NanumGothic.ttf", "/Library/Fonts/NanumGothicBold.ttf"),
]

# Fallback font names until ensure_fonts_registered() runs.
KOREAN_FONT_NAME = "Helvetica"  # single-weight Korean font
KFONT = "Helvetica"             # Korean family, regular
KFONT_BOLD = "Helvetica"        # Korean family, bold
_FONTS_REGISTERED = False


def _try_register_font(name, path, subfont_index=None):
    """Register a single TTF/TTC font; return True on success."""
    try:
        if subfont_index is not None:
            pdfmetrics.registerFont(TTFont(name, path, subfontIndex=subfont_index))
        else:
            pdfmetrics.registerFont(TTFont(name, path))
        return True
    except Exception as e:
        print(f"warning: could not register font {path}: {e}", file=sys.stderr)
        return False


def ensure_fonts_registered():
    """Idempotently register Korean fonts and update the module-level font
    names. Registration is lazy so importing this module has no side effects."""
    global KOREAN_FONT_NAME, KFONT, KFONT_BOLD, _FONTS_REGISTERED
    if _FONTS_REGISTERED:
        return
    _FONTS_REGISTERED = True

    for font_path in KOREAN_FONT_PATHS:
        if os.path.exists(font_path):
            subfont = 0 if font_path.endswith('.ttc') else None
            if _try_register_font('KoreanFont', font_path, subfont):
                KOREAN_FONT_NAME = "KoreanFont"
                break

    KFONT = KOREAN_FONT_NAME
    KFONT_BOLD = KOREAN_FONT_NAME
    for reg_path, bold_path in KFONT_CANDIDATES:
        if os.path.exists(reg_path) and os.path.exists(bold_path):
            if (_try_register_font('KFont', reg_path)
                    and _try_register_font('KFont-Bold', bold_path)):
                pdfmetrics.registerFontFamily(
                    'KFont', normal='KFont', bold='KFont-Bold',
                    italic='KFont', boldItalic='KFont-Bold')
                KFONT = 'KFont'
                KFONT_BOLD = 'KFont-Bold'
                break


# Paths
SCRIPT_DIR = Path(__file__).parent
DATA_DIR = SCRIPT_DIR.parent / "src" / "data"
OUTPUT_DIR = SCRIPT_DIR / "output"

# Colors
NAVY = HexColor('#2d3748')
ACCENT = HexColor('#4a5568')
LIGHT_GRAY_HEX = '#718096'
LIGHT_GRAY = HexColor(LIGHT_GRAY_HEX)
LINK_BLUE = '#2563eb'        # Tailwind blue-600 for journal/IF text and links
HIGHLIGHT_BG = '#f0f4f8'     # shaded background for first/corresponding entries
ROLE_GRAY = '#6b7280'        # non-PI role label
HEADER_TEXT_HEX = '#e2e8f0'  # light text on the navy header band


def load_json(filename):
    """Load JSON data from the data directory."""
    filepath = DATA_DIR / filename
    if not filepath.exists():
        print(f"error: data file not found: {filepath}", file=sys.stderr)
        sys.exit(1)
    with open(filepath, 'r', encoding='utf-8') as f:
        return json.load(f)


def load_cv_data():
    """Load and bundle all CV data files."""
    return {
        'professor': load_json("professor.json"),
        'journals': load_json("journals.json"),
        'projects': load_json("projects.json"),
        'if_data': load_json("IF.json"),
    }


KO_REQUIRED_KEYS = [
    'name', 'header_title', 'header_org', 'experience', 'education',
    'Research Interests', 'Honors and Awards',
    'Professional Activities/Memberships',
]


def validate_inputs(data, lang):
    """Fail loudly on structurally broken data instead of silently rendering
    an incomplete CV."""
    errors = []
    professor = data['professor']
    for key in ['name', 'email', 'phone', 'experience', 'education']:
        if not professor.get(key):
            errors.append(f"professor.json: missing required key '{key}'")
    for pub in data['journals']:
        for key in ['year', 'id', 'authors', 'title', 'journal']:
            if key not in pub:
                errors.append(f"journals.json: entry {pub.get('id', '?')} missing '{key}'")
    for proj in data['projects']:
        for key in ['title', 'period', 'role']:
            if key not in proj:
                errors.append(f"projects.json: entry missing '{key}': {str(proj)[:60]}")
    if lang == 'ko':
        kod = professor.get('ko')
        if not kod:
            errors.append("professor.json: Korean CV requires a 'ko' key")
        else:
            for key in KO_REQUIRED_KEYS:
                if key not in kod:
                    errors.append(f"professor.json: 'ko' missing '{key}'")
    if errors:
        for err in errors:
            print(f"error: {err}", file=sys.stderr)
        sys.exit(1)


def ko_sanitize(text):
    """Replace punctuation glyphs missing from the Korean CV font (NanumSquareNeo)
    with supported equivalents so they don't render as tofu boxes."""
    if not text:
        return text
    return (text
            .replace('・', '·')   # ・ KATAKANA MIDDLE DOT -> · MIDDLE DOT
            .replace('ㆍ', '·'))   # ㆍ HANGUL ARAEA -> · MIDDLE DOT


# ---------------------------------------------------------------------------
# Bilingual labels and Korean content
# ---------------------------------------------------------------------------
LABELS = {
    'en': {
        'cv_title': 'CURRICULUM VITAE',
        'phone': 'Phone', 'email': 'E-mail',
        'rrn': 'Resident Registration No.', 'address': 'Address', 'account': 'Bank Account',
        'research_interests': 'Research Interests',
        'experience': 'Professional Experience',
        'education': 'Education',
        'awards': 'Honors and Awards',
        'activities': 'Professional Activities',
        'publications': 'Publications',
        'pub_note': '* Shaded entries indicate first author or corresponding author publications.',
        'journal_articles': 'Journal Articles',
        'in_submission': 'In Submission',
        'in_press': 'In Press (accepted; offline publication scheduled)',
        'in_press_tag': 'In press',
        'earlier_grants': 'Earlier Grants (awarded before {ym})',
        'total': 'Total', 'corresponding': 'Corresponding', 'coauthor': 'Co-Author',
        'top10': 'JCR top 10%',
        'top10_sci': 'JCR top 10% (SCI(E) only)',
        'submitted': 'Submitted',
        'grants': 'Research Grants',
        'grant_note': '* Only grants led as principal investigator (lead or participating institution) are listed; shaded entries indicate funding ≥ 10B KRW.',
        'ongoing': 'Ongoing Grants', 'completed': 'Completed Grants',
        'since': 'since',
    },
    'ko': {
        'cv_title': '이력서',
        'phone': '전화', 'email': '이메일',
        'rrn': '주민등록번호', 'address': '주소', 'account': '계좌번호',
        'research_interests': '연구 분야',
        'experience': '주요 경력',
        'education': '학력',
        'awards': '수상 경력',
        'activities': '학회 및 대외 활동',
        'publications': '연구 논문',
        'pub_note': '* 음영 표시는 제1저자 또는 교신저자 논문입니다.',
        'journal_articles': '학술지 논문',
        'in_submission': '투고 중',
        'in_press': '게재 확정 (게재예정)',
        'in_press_tag': '게재 확정',
        'earlier_grants': '5년 이전 과제 ({ym} 이전 수주)',
        'total': '총', 'corresponding': '교신저자', 'coauthor': '공저자',
        'top10': 'JCR 상위 10% 이내',
        'top10_sci': 'JCR 상위 10% 이내(SCI(E) 기준)',
        'submitted': '투고 중',
        'grants': '연구 과제',
        'grant_note': '* 연구책임자(총괄책임·참여기관 책임자)로 수행한 과제만 표기하며, 음영 표시는 100억 원 이상 과제입니다.',
        'ongoing': '진행 중 과제', 'completed': '완료 과제',
        'since': '이후',
    },
}

class SectionHeader(Flowable):
    """Custom flowable for section headers with icon."""
    def __init__(self, text, icon_char="●", subtitle=None,
                 title_font="Helvetica-Bold", subtitle_font="Helvetica", uppercase=True):
        Flowable.__init__(self)
        self.text = text
        self.icon_char = icon_char
        self.subtitle = subtitle
        self.title_font = title_font
        self.subtitle_font = subtitle_font
        self.uppercase = uppercase
        self.width = 17*cm
        self.height = 1.2*cm
        # Never let a section header sit alone at the bottom of a page,
        # separated from the content that follows it.
        self.keepWithNext = 1

    def draw(self):
        title = self.text.upper() if self.uppercase else self.text

        # Draw icon circle
        self.canv.setFillColor(NAVY)
        self.canv.circle(0.4*cm, 0.4*cm, 0.35*cm, fill=1, stroke=0)

        # Draw icon character (white)
        self.canv.setFillColor(white)
        self.canv.setFont("Helvetica-Bold", 10)
        self.canv.drawCentredString(0.4*cm, 0.25*cm, self.icon_char)

        # Draw section title
        self.canv.setFillColor(NAVY)
        self.canv.setFont(self.title_font, 13)
        self.canv.drawString(1.2*cm, 0.25*cm, title)

        # Draw subtitle if present (lighter color)
        if self.subtitle:
            title_width = self.canv.stringWidth(title, self.title_font, 13)
            self.canv.setFillColor(LIGHT_GRAY)
            self.canv.setFont(self.subtitle_font, 11)
            self.canv.drawString(1.2*cm + title_width + 0.2*cm, 0.25*cm, self.subtitle)


class TimelineItem(Flowable):
    """Custom flowable for timeline items with bullet."""
    def __init__(self, has_bullet=True):
        Flowable.__init__(self)
        self.has_bullet = has_bullet
        self.width = 0.5*cm
        self.height = 0.5*cm

    def draw(self):
        if self.has_bullet:
            self.canv.setFillColor(NAVY)
            # Diamond shape
            self.canv.saveState()
            self.canv.translate(0.15*cm, 0.15*cm)
            self.canv.rotate(45)
            self.canv.rect(-0.08*cm, -0.08*cm, 0.16*cm, 0.16*cm, fill=1, stroke=0)
            self.canv.restoreState()


def create_styles(lang='en'):
    """Create custom paragraph styles. In Korean mode, text styles that carry
    Hangul use the Korean font family (with a real bold weight); the publication
    list stays in Helvetica since those entries are English."""
    ko = (lang == 'ko')
    base = KFONT if ko else 'Helvetica'
    bold = KFONT_BOLD if ko else 'Helvetica-Bold'
    oblique = KFONT if ko else 'Helvetica-Oblique'

    styles = getSampleStyleSheet()

    # Header name style (white on dark)
    styles.add(ParagraphStyle(
        name='HeaderName',
        fontName=base,
        fontSize=28,
        textColor=white,
        alignment=TA_LEFT,
        spaceAfter=2,
    ))

    # Header contact style
    styles.add(ParagraphStyle(
        name='HeaderContact',
        fontName=base,
        fontSize=10,
        textColor=white,
        alignment=TA_LEFT,
        spaceAfter=1,
    ))

    # Summary style
    styles.add(ParagraphStyle(
        name='Summary',
        fontName=base,
        fontSize=10,
        textColor=black,
        alignment=TA_JUSTIFY,
        leading=14,
        spaceBefore=10,
        spaceAfter=10,
    ))

    # Date style (left column)
    styles.add(ParagraphStyle(
        name='Date',
        fontName=base,
        fontSize=10,
        textColor=ACCENT,
        alignment=TA_LEFT,
        leading=14,
    ))

    # Item title style
    styles.add(ParagraphStyle(
        name='ItemTitle',
        fontName=bold,
        fontSize=10,
        textColor=black,
        alignment=TA_LEFT,
        leading=14,
    ))

    # Item subtitle style (institution)
    styles.add(ParagraphStyle(
        name='ItemSubtitle',
        fontName=oblique,
        fontSize=10,
        textColor=ACCENT,
        alignment=TA_LEFT,
        leading=13,
    ))

    # Item description style
    styles.add(ParagraphStyle(
        name='ItemDesc',
        fontName=base,
        fontSize=9,
        textColor=LIGHT_GRAY,
        alignment=TA_LEFT,
        leading=12,
    ))

    # Publication style (with hanging indent)
    styles.add(ParagraphStyle(
        name='Publication',
        fontName='Helvetica',
        fontSize=9,
        textColor=black,
        alignment=TA_JUSTIFY,
        leading=12,
        spaceBefore=2,
        spaceAfter=4,
        leftIndent=10,
        firstLineIndent=-10,
    ))

    # Highlighted publication style (for first author or corresponding, with hanging indent)
    styles.add(ParagraphStyle(
        name='PublicationHighlight',
        fontName='Helvetica',
        fontSize=9,
        textColor=black,
        alignment=TA_JUSTIFY,
        leading=12,
        spaceBefore=2,
        spaceAfter=4,
        backColor=HexColor(HIGHLIGHT_BG),
        leftIndent=10,
        firstLineIndent=-10,
    ))

    # Subsection style
    styles.add(ParagraphStyle(
        name='Subsection',
        fontName=bold,
        fontSize=10,
        textColor=NAVY,
        alignment=TA_LEFT,
        spaceBefore=8,
        spaceAfter=4,
    ))

    # Centered document title ("CURRICULUM VITAE" / "이력서")
    styles.add(ParagraphStyle(
        name='CVTitle',
        fontName=bold,
        fontSize=22,
        textColor=NAVY,
        alignment=TA_CENTER,
        spaceAfter=6,
    ))

    # Research-interest bullet line
    styles.add(ParagraphStyle(
        name='Interest',
        fontName=base,
        fontSize=9,
        textColor=black,
        alignment=TA_LEFT,
        leading=12,
        spaceBefore=1,
        spaceAfter=1,
        leftIndent=12,
        firstLineIndent=-7,
    ))

    # Research-interest group heading (category line above sub-bullets)
    styles.add(ParagraphStyle(
        name='InterestGroup',
        fontName=bold,
        fontSize=9.5,
        textColor=NAVY,
        alignment=TA_LEFT,
        leading=12,
        spaceBefore=4,
        spaceAfter=1,
        leftIndent=0,
    ))

    # Research-interest sub-bullet under a group heading
    styles.add(ParagraphStyle(
        name='InterestSub',
        fontName=base,
        fontSize=9,
        textColor=black,
        alignment=TA_LEFT,
        leading=12,
        spaceBefore=0.5,
        spaceAfter=0.5,
        leftIndent=22,
        firstLineIndent=-8,
    ))

    # Professional-activity bullet line
    styles.add(ParagraphStyle(
        name='Activity',
        fontName=base,
        fontSize=9,
        textColor=black,
        alignment=TA_LEFT,
        leading=12,
        spaceBefore=2,
        spaceAfter=2,
        leftIndent=12,
        firstLineIndent=-7,
    ))

    # Right-aligned footnotes under section headers
    styles.add(ParagraphStyle(
        name='PubNote',
        fontName=base,
        fontSize=8,
        textColor=LIGHT_GRAY,
        alignment=TA_RIGHT,
    ))
    styles.add(ParagraphStyle(
        name='GrantNote',
        fontName=base,
        fontSize=8,
        textColor=LIGHT_GRAY,
        alignment=TA_RIGHT,
    ))

    # Compact one-line project entries (plain / large-grant highlight)
    styles.add(ParagraphStyle(
        name='ProjectCompact',
        fontName=base,
        fontSize=9,
        textColor=black,
        alignment=TA_LEFT,
        leading=12,
        spaceBefore=2,
        spaceAfter=3,
        leftIndent=12,
        firstLineIndent=-7,
    ))
    styles.add(ParagraphStyle(
        name='ProjectHighlight',
        fontName=base,
        fontSize=9,
        textColor=black,
        alignment=TA_LEFT,
        leading=12,
        spaceBefore=2,
        spaceAfter=3,
        leftIndent=12,
        firstLineIndent=-7,
        backColor=HexColor(HIGHLIGHT_BG),
    ))

    return styles


def create_header_table(professor, lang='en', personal=None):
    """Create the header with dark background, photo, and affiliation."""
    ko = (lang == 'ko')
    styles = create_styles(lang)
    base = KFONT if ko else 'Helvetica'
    L = LABELS[lang]
    kod = professor.get('ko') or {}  # Korean overlay from professor.json

    # Name styling: regular font
    name_html = kod['name'] if ko else professor["name"]

    # Current affiliations
    affiliation_line1 = ""
    affiliation_line2 = ""
    if ko:
        affiliation_line1 = kod.get('header_title', '')
        affiliation_line2 = kod.get('header_org', '')
    else:
        for exp in professor.get("experience", []):
            if isinstance(exp, dict):
                # New object format
                position = exp.get("position", "")
                institution = exp.get("institution", "")
                period = exp.get("period", "")
                if ("Director" in position or "Head" in position) and ("Present" in period or "present" in period):
                    affiliation_line1 = position
                    department = exp.get("Department", "")
                    if department:
                        affiliation_line2 = f"{department}<br/>{institution}"
                    else:
                        affiliation_line2 = institution.replace(", ", "<br/>")
                    break
            else:
                # Legacy string format
                if "Director" in exp and ("Present" in exp or "present" in exp):
                    parts = exp.split(", ")
                    if len(parts) >= 3:
                        affiliation_line1 = parts[0]  # Director
                        affiliation_line2 = f"{parts[1]}, {parts[2]}"  # Division, Institution
                        break

    # Name style
    name_style = ParagraphStyle(
        name='HeaderName',
        fontName=base,
        fontSize=18,
        textColor=white,
        alignment=TA_LEFT,
        leading=22,
        spaceAfter=4,
    )

    # Affiliation style with tighter leading
    affiliation_style = ParagraphStyle(
        name='HeaderAffiliation',
        fontName=base,
        fontSize=9,
        textColor=HexColor(HEADER_TEXT_HEX),
        alignment=TA_LEFT,
        leading=12,
        spaceAfter=6,
    )

    name_para = Paragraph(name_html, name_style)
    affiliation_para = None
    if affiliation_line1:
        affiliation_text = f'{affiliation_line1}<br/>{affiliation_line2}'
        affiliation_para = Paragraph(affiliation_text, affiliation_style)

    phone_para = Paragraph(f"<b>{L['phone']}</b>  {professor['phone']}", styles['HeaderContact'])
    email_para = Paragraph(f"<b>{L['email']}</b>  {professor['email']}", styles['HeaderContact'])

    # Optional personal-info lines (RRN / address / bank account) for the
    # rarely-used administrative variant; sourced from the gitignored
    # personal_info.json, never from src/data.
    personal_paras = []
    if personal:
        account_text = f"{personal['bank']} {personal['account_number']}"
        for label_key, value in [('rrn', personal['rrn']),
                                 ('address', personal['address']),
                                 ('account', account_text)]:
            personal_paras.append(
                Paragraph(f"<b>{L[label_key]}</b>  {value}", styles['HeaderContact']))

    # Right column: photo
    image_path = SCRIPT_DIR.parent / "public" / professor.get("image", "").lstrip("/")
    if not image_path.exists():
        image_path = SCRIPT_DIR.parent / "src" / "assets" / "images" / "members" / "professor.jpeg"

    if image_path.exists():
        try:
            prof_image = Image(str(image_path), width=2.5*cm, height=3.2*cm)
        except Exception as e:
            print(f"warning: could not load profile image {image_path}: {e}", file=sys.stderr)
            prof_image = Spacer(1, 1)
    else:
        prof_image = Spacer(1, 1)

    # Left column content stacked vertically
    left_content = [[name_para]]
    if affiliation_para:
        left_content.append([affiliation_para])
    left_content.append([phone_para])
    left_content.append([email_para])
    for para in personal_paras:
        left_content.append([para])
    left_table = Table(left_content, colWidths=[12*cm])
    left_table.setStyle(TableStyle([
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))

    # Combine left and right
    header_row = [[left_table, prof_image]]
    header_table = Table(header_row, colWidths=[13*cm, 4*cm])
    header_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), NAVY),
        ('LEFTPADDING', (0, 0), (0, 0), 15),
        ('RIGHTPADDING', (1, 0), (1, 0), 15),
        ('TOPPADDING', (0, 0), (-1, -1), 15),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 15),
        ('VALIGN', (0, 0), (0, 0), 'MIDDLE'),  # center text so photo-driven banner height leaves no dead band below the contact lines
        ('VALIGN', (1, 0), (1, 0), 'MIDDLE'),
        ('ALIGN', (1, 0), (1, 0), 'RIGHT'),
    ]))

    return header_table


def make_section_header(title, icon="●", subtitle=None, gap=6, lang='en'):
    """Section header followed by a gap, chained with keepWithNext so the
    header is never stranded at the bottom of a page away from its first content."""
    if lang == 'ko':
        header = SectionHeader(title, icon, subtitle,
                               title_font=KFONT_BOLD, subtitle_font=KFONT, uppercase=False)
    else:
        header = SectionHeader(title, icon, subtitle)
    spacer = Spacer(1, gap)
    spacer.keepWithNext = 1  # chain header -> gap -> first content flowable
    return [header, spacer]


def create_timeline_entry(date_text, title, subtitle=None, description=None, styles=None):
    """Create a timeline entry with date, bullet, and content."""
    content_parts = [Paragraph(title, styles['ItemTitle'])]
    if subtitle:
        content_parts.append(Paragraph(subtitle, styles['ItemSubtitle']))
    if description:
        content_parts.append(Paragraph(description, styles['ItemDesc']))

    # Stack content vertically
    content_table = Table([[p] for p in content_parts], colWidths=[13*cm])
    content_table.setStyle(TableStyle([
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))

    # Create timeline row: [bullet] [date] [content]
    date_para = Paragraph(date_text, styles['Date'])
    bullet = TimelineItem(has_bullet=True)

    row = [[bullet, date_para, content_table]]
    entry_table = Table(row, colWidths=[0.6*cm, 2.2*cm, 13*cm])
    entry_table.setStyle(TableStyle([
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))

    return entry_table


def extract_years(text):
    """All 4-digit years found in a string."""
    return re.findall(r'(\d{4})', text or "")


def first_year(text):
    """First 4-digit year in a string as int, or 0 (used for sorting)."""
    years = extract_years(text)
    return int(years[0]) if years else 0


def format_year_range(period):
    """Education-style year display: 'Y0 - Y1', 'Y0', or ''."""
    years = extract_years(period)
    if len(years) >= 2:
        return f"{years[0]} - {years[1]}"
    if len(years) == 1:
        return years[0]
    return ""


def format_period_range(period_str):
    """Parse date range string and return formatted display.

    Handles formats like:
    - "2023.3-Present"
    - "2011.8-2011.12"
    - "2025.05 - 2025.12"
    """
    # Clean up the string
    period = period_str.strip()

    # Check for Present
    is_present = "present" in period.lower()

    # Find all year.month patterns
    date_pattern = r'(\d{4})\.(\d{1,2})'
    matches = re.findall(date_pattern, period)

    if not matches:
        # Try just year pattern
        year_pattern = r'(\d{4})'
        years = re.findall(year_pattern, period)
        if years:
            if is_present:
                return f"{years[0]} -\nPresent"
            elif len(years) >= 2:
                return f"{years[0]} -\n{years[1]}"
            else:
                return years[0]
        return period

    # Format: YYYY.MM
    if len(matches) >= 1:
        start_year, start_month = matches[0]
        start_str = f"{start_year}.{int(start_month):02d}"

        if is_present:
            return f"{start_str} -\nPresent"
        elif len(matches) >= 2:
            end_year, end_month = matches[1]
            end_str = f"{end_year}.{int(end_month):02d}"
            return f"{start_str} -\n{end_str}"
        else:
            return start_str

    return period


def abbreviate_name(full_name):
    """Convert full name to abbreviated format:
    'Ho Won Lee' -> 'H.W. Lee'
    'Dong-Kyu Kim' -> 'D.-K. Kim'
    """
    parts = full_name.strip().split()
    if len(parts) < 2:
        return full_name
    # Last word is the last name, everything else becomes initials
    last_name = parts[-1]

    initials_parts = []
    for p in parts[:-1]:
        # Handle hyphenated names like "Dong-Kyu" -> "D.-K."
        if '-' in p:
            hyphen_parts = p.split('-')
            hyphen_initials = '-'.join([hp[0].upper() + '.' for hp in hyphen_parts if hp])
            initials_parts.append(hyphen_initials)
        else:
            initials_parts.append(p[0].upper() + '.')

    initials = ''.join(initials_parts)
    return f"{initials} {last_name}"


def format_authors(authors, highlight_name="Ho Won Lee"):
    """Format author list, highlighting the professor's name. Only show * for Ho Won Lee if corresponding."""
    formatted = []
    for author in authors:
        is_corresponding = '*' in author
        clean_name = author.replace('^', '').replace('*', '').replace('+', '')
        abbrev_name = abbreviate_name(clean_name)

        if highlight_name.lower() in clean_name.lower():
            # Only show * for Ho Won Lee when he is corresponding author
            if is_corresponding:
                formatted.append(f"<b>{abbrev_name}</b><super>*</super>")
            else:
                formatted.append(f"<b>{abbrev_name}</b>")
        else:
            # Other authors: don't show * marker
            formatted.append(abbrev_name)
    return ", ".join(formatted)


def is_first_or_corresponding(authors, name="Ho Won Lee"):
    """Check if the name is first author or corresponding author."""
    if not authors:
        return False

    # Check first author
    first_author = authors[0].replace('^', '').replace('*', '').replace('+', '')
    if name.lower() in first_author.lower():
        return True

    return is_corresponding_author(authors, name)


def is_corresponding_author(authors, name="Ho Won Lee"):
    """Check if the name is marked (*) as corresponding author."""
    for author in authors or []:
        if '*' in author:
            clean_name = author.replace('^', '').replace('*', '').replace('+', '')
            if name.lower() in clean_name.lower():
                return True
    return False


def pick(value, lang='en'):
    """Return value[lang] for {'en':.., 'ko':..} bilingual dicts, else value itself."""
    return value.get(lang, value) if isinstance(value, dict) else value


def doi_link_markup(doi):
    """Blue [DOI]/[SSRN]/[arXiv] link markup for a DOI string."""
    doi_url = f"https://doi.org/{doi}"
    if 'ssrn' in doi.lower():
        link_text = 'SSRN'
    elif 'arxiv' in doi.lower():
        link_text = 'arXiv'
    else:
        link_text = 'DOI'
    return f' <font color="{LINK_BLUE}"><link href="{doi_url}">[{link_text}]</link></font>'


def journal_with_if(journal, if_data):
    """Italic journal name, with blue impact-factor info when known."""
    if journal in if_data:
        return f'<i>{journal}</i><font color="{LINK_BLUE}"> ({if_data[journal]})</font>'
    return f'<i>{journal}</i>'


def get_pub_sort_key(pub):
    """Sort newest year first, then highest id number first."""
    match = re.search(r'\d+', pub['id'])
    num = -int(match.group()) if match else 0
    return (-pub['year'], num)


def is_pi_role(proj):
    return pick(proj['role']).upper() in ['PI', 'CO-PI']


def get_project_start_year(proj):
    return first_year(pick(proj['period']))


def get_funding_amount_billion(proj):
    """Extract funding amount in billions of KRW from a project."""
    if not proj.get('fundingAmount'):
        return 0.0
    amount_str = pick(proj['fundingAmount'])
    match = re.search(r'([\d.]+)B', amount_str)
    if match:
        try:
            return float(match.group(1))
        except ValueError:
            return 0.0
    return 0.0


def is_large_grant(proj):
    """Grants with funding >= 10B KRW get the shaded highlight."""
    return get_funding_amount_billion(proj) >= 10


# ---------------------------------------------------------------------------
# Section builders
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class CVContext:
    """Everything a section builder needs to render one language's CV."""
    lang: str
    professor: dict
    kod: dict        # Korean overlay from professor['ko'] ({} when absent)
    journals: list
    projects: list
    if_data: dict
    labels: dict
    styles: object
    personal: dict = None  # RRN/address/account for the personal variant
    doi_filter: dict = None   # {doi_lower: set(flags)} flags ⊂ {'inpress','esci'} — when set, only these papers are listed
    pub_subtitle: str = None  # overrides the '(2024-2026)' subtitle of the publications section
    grants_from: str = None   # 'YYYY.MM' — list only grants awarded (started) on/after this month
    section_breaks: bool = True  # start Publications and Research Grants on a new page
    if_override: dict = None  # {doi_lower: 'IF x, JCR y%'} — per-paper IF text replacing the IF.json value (e.g. publication-year JCR)

    @property
    def ko(self):
        return self.lang == 'ko'

    def fund_amount(self, billion):
        """Localized funding amount: '23.2B KRW' (en) or '232억 원' (ko)."""
        if self.ko:
            eok = billion * 10  # 1B KRW = 10억 원
            return (f"{int(eok)}억 원" if abs(eok - round(eok)) < 1e-6 else f"{eok:.1f}억 원")
        if billion < 10:   # two decimals for small grants so the listed items add up to the subtotal
            return f"{billion:.2f}".rstrip('0').rstrip('.') + "B KRW"
        return f"{billion:.1f}B KRW"


def render_publication(pub, number, ctx, status=None, journal_tag=None):
    """One numbered publication line; status switches to the in-submission format."""
    authors = format_authors(pub['authors'])
    title = pub['title']
    journal = pub['journal']

    if status is None:
        vol_info = ""
        if pub.get('volume'):
            vol_info += f", {pub['volume']}"
        if pub.get('pages'):
            vol_info += f", {pub['pages']}"
        if_data = ctx.if_data
        ov = (ctx.if_override or {}).get(str(pub.get('doi', '')).lower().strip())
        if ov:   # per-paper override (e.g. publication-year JCR when the current-year capture is unavailable)
            if_data = {**ctx.if_data, journal: ov}
        jtxt = journal_with_if(journal, if_data)
        if journal_tag:   # e.g. 'ESCI' — index note right after the journal name
            jtxt = jtxt.replace(journal, f"{journal} [{journal_tag}]", 1)
        text = f"{number}. {authors}, \"{title}\", {jtxt}{vol_info}."
    else:
        # Skip the journal name when it just restates the status/preprint server
        skip_journal = (
            journal.lower() == status.lower() or
            'preprint' in journal.lower() or
            journal.lower() in ['submitted', 'ssrn', 'arxiv']
        )
        if skip_journal:
            text = f"{number}. {authors}, \"{title}\", {status}."
        else:
            text = f"{number}. {authors}, \"{title}\", {journal_with_if(journal, ctx.if_data)}, {status}."

    if pub.get('doi'):
        text += doi_link_markup(pub['doi'])

    # Highlighted style if first author or corresponding
    style_name = 'PublicationHighlight' if is_first_or_corresponding(pub['authors']) else 'Publication'
    return Paragraph(text, ctx.styles[style_name])


def format_project_line(proj, ctx):
    """Create a compact one-line project entry."""
    title_en = pick(proj['title'])
    title_ko = proj['title'].get('ko', '') if isinstance(proj['title'], dict) else ''
    if ctx.ko:
        title_ko = ko_sanitize(title_ko)
    period = pick(proj['period'])
    role = pick(proj['role'])
    agency = pick(proj['fundingAgency'])

    # Role color (PI and Co-PI both blue) and localized label
    role_upper = role.upper()
    role_hex = LINK_BLUE if role_upper in ['PI', 'CO-PI'] else ROLE_GRAY
    role_label = ({'PI': '총괄책임', 'CO-PI': '참여기관 책임자'}.get(role_upper, role)
                  if ctx.ko else role)

    # Localized funding amount
    amount = ''
    if proj.get('fundingAmount'):
        amount = ctx.fund_amount(get_funding_amount_billion(proj))

    # Shorten year format: 2021.01 => 21.01, and replace " - " with "~"
    period = re.sub(r'(\d{4})\.', lambda m: m.group(1)[2:] + '.', period).replace(' - ', ' ~ ')

    # Format: Title | Period | Agency | Role | Budget — all in one line.
    # Korean CV leads with the Korean title; English CV leads with English.
    if ctx.ko and title_ko:
        line = f'•&nbsp;&nbsp;{title_ko}'
    else:
        line = f'•&nbsp;&nbsp;{title_en}'
        if title_ko:
            line += f' <font face="{KOREAN_FONT_NAME}" color="{LIGHT_GRAY_HEX}">({title_ko})</font>'
    line += f' | {period} | {agency} |'
    line += f' <font color="{role_hex}"><b>{role_label}</b></font>'
    if amount:
        line += f' | <font color="{LINK_BLUE}">{amount}</font>'
    note = proj.get('note')            # optional remark, e.g. {"ko": "26년 책임자 변경", "en": "PI changed in 2026"}
    if note:
        note = pick(note) if isinstance(note, dict) else str(note)
        if ctx.ko and isinstance(proj.get('note'), dict):
            note = proj['note'].get('ko', note)
        line += f' <font color="{LIGHT_GRAY_HEX}">({note})</font>'

    return line


def build_title(ctx):
    return [
        Paragraph(ctx.labels['cv_title'], ctx.styles['CVTitle']),
        Spacer(1, 12),
    ]


def build_header(ctx):
    flow = [
        create_header_table(ctx.professor, ctx.lang, personal=ctx.personal),
        Spacer(1, 4),
    ]
    ids = ctx.professor.get('ids') or []   # [{"label": "Scopus Author ID", "value": "..."}, ...]
    if ids:
        id_text = "   ·   ".join(f"<b>{d['label']}</b> {d['value']}" for d in ids if d.get('value'))
        flow.append(Paragraph(id_text, ctx.styles['PubNote']))
        flow.append(Spacer(1, 2))
    flow.append(HRFlowable(width="100%", thickness=2, color=NAVY, spaceAfter=8))
    return flow


def build_summary(ctx):
    summary_text = ctx.professor.get("bio", "")
    if not summary_text:
        return []
    return [Paragraph(summary_text, ctx.styles['Summary'])]


def build_interests(ctx):
    if not ctx.professor.get("Research Interests"):
        return []
    flow = make_section_header(ctx.labels['research_interests'], "◈", lang=ctx.lang)
    interests = ctx.kod['Research Interests'] if ctx.ko else ctx.professor["Research Interests"]
    for entry in interests:
        if isinstance(entry, dict):
            # Grouped format: {"category": str, "items": [str, ...]}
            category = entry.get("category", "")
            if category:
                flow.append(Paragraph(category, ctx.styles['InterestGroup']))
            for item in entry.get("items", []):
                flow.append(Paragraph(f"–&nbsp;&nbsp;{item}", ctx.styles['InterestSub']))
        else:
            # Legacy flat format: plain string bullet
            flow.append(Paragraph(f"•&nbsp;&nbsp;{entry}", ctx.styles['Interest']))
    flow.append(Spacer(1, 6))
    return flow


def build_experience(ctx):
    flow = make_section_header(ctx.labels['experience'], "◆", lang=ctx.lang)

    # Sort experience by start year (newest first)
    def exp_start_year(exp):
        if isinstance(exp, dict):
            period = exp.get("period", "")
        else:
            parts = exp.split(", ")
            period = parts[-1] if parts else ""
        return first_year(period)

    for exp in sorted(ctx.professor["experience"], key=exp_start_year, reverse=True):
        if isinstance(exp, dict):
            # New object format
            position = exp.get("position", "")
            department = exp.get("Department", "")
            institution = exp.get("institution", "")
            period = exp.get("period", "")
            if ctx.ko:
                # Look up Korean translation by period key
                ko_exp = ctx.kod.get('experience', {}).get(period)
                if ko_exp:
                    position = ko_exp['position']
                    subtitle = ko_exp['org']
                else:
                    subtitle = f"{department}<br/>{institution}" if department else institution
            # Combine department and institution with line break
            elif department:
                subtitle = f"{department}<br/>{institution}"
            else:
                subtitle = institution
        else:
            # Legacy string format: "Position, Institution, Period"
            parts = exp.split(", ")
            if len(parts) >= 3:
                position = parts[0]
                subtitle = ", ".join(parts[1:-1])
                period = parts[-1]
            else:
                position = exp
                subtitle = ""
                period = ""

        flow.append(create_timeline_entry(
            format_period_range(period),
            position,
            subtitle if subtitle else None,
            None,
            ctx.styles
        ))
    return flow


def build_education(ctx):
    flow = [Spacer(1, 6)]
    flow.extend(make_section_header(ctx.labels['education'], "◇", lang=ctx.lang))

    for edu in ctx.professor["education"]:
        if isinstance(edu, dict):
            # New object format
            degree = edu.get("degree", "")
            field = edu.get("field", "")
            institution = edu.get("institution", "")
            period = edu.get("period", "")
            thesis = edu.get("thesis", "")
            advisor = edu.get("advisor", "")

            if ctx.ko:
                ko_edu = ctx.kod.get('education', {}).get(period, {})
                degree = ko_edu.get('degree', degree)
                field = ko_edu.get('field', field)
                institution = ko_edu.get('institution', institution)
                advisor = ko_edu.get('advisor', advisor)

            title = f"{degree}, {field}, {institution}"

            # Thesis and advisor as subtitle (thesis kept in English)
            subtitle = None
            description = None
            if thesis:
                if advisor:
                    subtitle = f"{thesis} ({advisor})"
                else:
                    subtitle = thesis
            elif ctx.ko and advisor:
                subtitle = f"지도교수: {advisor}"

            # Extract start and end years from period like "2003.3-2010.1"
            date_display = format_year_range(period)
        else:
            # Legacy string format: "Degree, Field, Institution, Year"
            parts = edu.split(", ")
            if len(parts) >= 3:
                title = parts[0]
                subtitle = ", ".join(parts[1:-1])
                year = parts[-1]
            else:
                title = edu
                subtitle = ""
                year = ""

            description = None
            legacy_years = extract_years(year)
            date_display = legacy_years[0] if legacy_years else ""

        flow.append(create_timeline_entry(
            date_display,
            title,
            subtitle if subtitle else None,
            description,
            ctx.styles
        ))
    return flow


def build_awards(ctx):
    awards_list = ctx.professor.get("Honors and Awards") or ctx.professor.get("Grants and Awards")
    if not awards_list:
        return []

    flow = [Spacer(1, 6)]
    flow.extend(make_section_header(ctx.labels['awards'], "★", lang=ctx.lang))

    if ctx.ko:
        for a in ctx.kod.get('Honors and Awards', []):
            flow.append(create_timeline_entry(
                a.get('year', ''), a.get('name', ''),
                a.get('org') or None, None, ctx.styles
            ))
        return flow

    for award in awards_list:
        # Parse: "Award Name, Date, Institution"
        parts = award.split(", ")
        if len(parts) >= 2:
            # Try to find date pattern
            date_str = ""
            award_parts = []
            for part in parts:
                if re.search(r'\d{4}', part):
                    date_str = part
                else:
                    award_parts.append(part)

            award_name = award_parts[0] if award_parts else parts[0]
            institution = ", ".join(award_parts[1:]) if len(award_parts) > 1 else ""

            # Extract year for display
            award_years = extract_years(date_str)
            date_display = award_years[0] if award_years else ""

            flow.append(create_timeline_entry(
                date_display,
                award_name,
                institution if institution else None,
                None,
                ctx.styles
            ))
    return flow


def build_activities(ctx):
    if not ctx.professor.get("Professional Activities/Memberships"):
        return []
    flow = [Spacer(1, 6)]
    flow.extend(make_section_header(ctx.labels['activities'], "●", lang=ctx.lang))
    activities = (ctx.kod['Professional Activities/Memberships'] if ctx.ko
                  else ctx.professor["Professional Activities/Memberships"])
    for activity in activities:
        flow.append(Paragraph(f"•&nbsp;&nbsp;{activity}", ctx.styles['Activity']))
    return flow


def build_publications(ctx):
    L = ctx.labels
    flow = [PageBreak()] if ctx.section_breaks else [Spacer(1, 6)]
    flow.extend(make_section_header(L['publications'], "■", subtitle=(ctx.pub_subtitle or "(2024-2026)"), gap=4, lang=ctx.lang))
    flow.append(Paragraph(L['pub_note'], ctx.styles['PubNote']))

    # Publications from 2024 onwards only, split into published vs in-submission.
    # With a DOI filter (application-specific recognition window) only the listed
    # papers are shown; those flagged 'inpress' go to a separate in-press group.
    in_press = []
    esci = []
    if ctx.doi_filter:
        recent_journals = [j for j in ctx.journals if str(j.get('doi', '')).lower().strip() in ctx.doi_filter]
        in_press = [j for j in recent_journals if 'inpress' in ctx.doi_filter[str(j.get('doi', '')).lower().strip()]]
        esci = [j for j in recent_journals if 'esci' in ctx.doi_filter[str(j.get('doi', '')).lower().strip()]]
        # in-press papers stay in the main list (tagged), not in a separate group
    else:
        recent_journals = [j for j in ctx.journals if j.get('year', 0) >= 2024]
    preprint_submitted = [j for j in recent_journals if j.get('status', '').lower() in ['submitted', 'preprint']]
    published_journals = [j for j in recent_journals if not j.get('status')]
    published_journals.sort(key=get_pub_sort_key)

    years = sorted(set(pub['year'] for pub in published_journals), reverse=True)

    # Count corresponding-author vs co-author publications
    journal_corresponding = sum(1 for pub in published_journals if is_corresponding_author(pub['authors']))
    journal_coauthor = len(published_journals) - journal_corresponding
    submitted_corresponding = sum(1 for pub in preprint_submitted if is_corresponding_author(pub['authors']))
    submitted_coauthor = len(preprint_submitted) - submitted_corresponding

    def format_pub_stats(total, corresponding, coauthor):
        """Format publication statistics, omitting zero values."""
        parts = [f"{L['total']}: {total}"]
        if corresponding > 0:
            parts.append(f"{L['corresponding']}: {corresponding}")
        if coauthor > 0:
            parts.append(f"{L['coauthor']}: {coauthor}")
        return ", ".join(parts)

    # Journal Articles (numbered continuously across year groups)
    flow.append(Spacer(1, 4))
    journal_stats = format_pub_stats(len(published_journals), journal_corresponding, journal_coauthor)

    def jcr_pct(pub):
        """JCR percentile from IF.json ('IF 11.4, JCR 1.9%' -> 1.9); None when only a quartile is given."""
        info = (ctx.if_override or {}).get(str(pub.get('doi', '')).lower().strip()) or ctx.if_data.get(pub.get('journal', '')) or next(
            (v for k, v in ctx.if_data.items() if k.lower() == str(pub.get('journal', '')).lower()), '')
        m = re.search(r'JCR\s*([\d.]+)\s*%', str(info))
        return float(m.group(1)) if m else None
    if esci:   # SCI(E) vs ESCI breakdown right after the total
        journal_stats = journal_stats.replace(f"{L['total']}: {len(published_journals)}",
            f"{L['total']}: {len(published_journals)} (SCI(E) {len(published_journals) - len(esci)}, ESCI {len(esci)})", 1)
    top10 = [p for p in published_journals if p not in esci and (jcr_pct(p) is not None and jcr_pct(p) <= 10.0)]
    if top10:
        t10_corr = sum(1 for p in top10 if is_corresponding_author(p['authors']))
        top10_label = L['top10_sci'] if esci else L['top10']   # make the ESCI exclusion explicit
        journal_stats += f" | {top10_label}: {len(top10)} ({L['corresponding']} {t10_corr}, {L['coauthor']} {len(top10) - t10_corr})"
    flow.append(Paragraph(f"<b>{L['journal_articles']}</b> ({journal_stats})", ctx.styles['Subsection']))

    pub_number = 1
    for year in years:
        flow.append(Spacer(1, 2))
        flow.append(Paragraph(f"<b><font size='10'>{year}</font></b>", ctx.styles['ItemDesc']))
        for pub in [p for p in published_journals if p['year'] == year]:
            flow.append(render_publication(pub, pub_number, ctx, journal_tag=('ESCI' if pub in esci else None)))
            pub_number += 1

    # In Submission (numbering restarts)
    if preprint_submitted:
        flow.append(Spacer(1, 4))
        preprint_submitted.sort(key=get_pub_sort_key)
        submitted_stats = format_pub_stats(len(preprint_submitted), submitted_corresponding, submitted_coauthor)
        flow.append(Paragraph(f"<b>{L['in_submission']}</b> ({submitted_stats})", ctx.styles['Subsection']))
        for i, pub in enumerate(preprint_submitted, 1):
            flow.append(render_publication(pub, i, ctx, status=L['submitted']))

    return flow


def get_project_start_ym(project):
    """'2026.01 - 2030.12' -> '2026.01' (zero-padded, lexicographically comparable)."""
    m = re.match(r'\s*(\d{4})\.(\d{1,2})', str(project.get('period', '')))
    return f"{m.group(1)}.{int(m.group(2)):02d}" if m else "0000.00"


def build_grants(ctx):
    # Only include PI/Co-PI projects with funding >= 0.1B KRW (1억원)
    pi_projects = [p for p in ctx.projects
                   if is_pi_role(p) and get_funding_amount_billion(p) >= 0.1]
    earlier = []
    if ctx.grants_from:   # application-specific window, e.g. 'most recent 5 years'
        earlier = sorted([p for p in pi_projects if get_project_start_ym(p) < ctx.grants_from],
                         key=get_project_start_year, reverse=True)
        pi_projects = [p for p in pi_projects if get_project_start_ym(p) >= ctx.grants_from]
    ongoing = sorted([p for p in pi_projects if p.get('status') == 'ongoing'],
                     key=get_project_start_year, reverse=True)
    completed = sorted([p for p in pi_projects if p.get('status') == 'completed'],
                       key=get_project_start_year, reverse=True)

    # Total funding amount and date range for the header subtitle
    total_funding = sum(get_funding_amount_billion(p) for p in pi_projects)
    earliest_year = min(get_project_start_year(p) for p in pi_projects) if pi_projects else 0
    if total_funding > 0 and ctx.grants_from:
        pi_only = sum(get_funding_amount_billion(p) for p in pi_projects if str(p.get('role', {}).get('en', p.get('role', ''))).strip() == 'PI')
        copi = total_funding - pi_only
        yr, mo = ctx.grants_from.split('.')
        if ctx.ko:
            total_funding_str = f"총괄책임 {ctx.fund_amount(pi_only)} · 참여기관 책임 {ctx.fund_amount(copi)}, {yr}.{int(mo)} 이후 수주"
        else:
            total_funding_str = f"PI {ctx.fund_amount(pi_only)} · Co-PI {ctx.fund_amount(copi)}, awarded since {yr}.{int(mo)}"
    elif total_funding > 0:
        if ctx.ko:
            total_funding_str = f"{ctx.fund_amount(total_funding)}, {earliest_year}년 이후"
        else:
            total_funding_str = f"{ctx.fund_amount(total_funding)} {ctx.labels['since']} {earliest_year}"
    else:
        total_funding_str = ""

    flow = [PageBreak()] if ctx.section_breaks else [Spacer(1, 6)]
    flow.extend(make_section_header(
        ctx.labels['grants'], "◆",
        subtitle=f"({total_funding_str})" if total_funding_str else None,
        gap=4, lang=ctx.lang))
    flow.append(Paragraph(ctx.labels['grant_note'], ctx.styles['GrantNote']))

    if ongoing:
        flow.append(Spacer(1, 4))  # match the gap before the Journal Articles subsection
        ongoing_total = sum(get_funding_amount_billion(p) for p in ongoing)
        ongoing_total_str = f"({ctx.fund_amount(ongoing_total)})" if ongoing_total > 0 else ""
        flow.append(Paragraph(f"<b>{ctx.labels['ongoing']}</b> {ongoing_total_str}", ctx.styles['Subsection']))
        for proj in ongoing:
            style_name = 'ProjectHighlight' if is_large_grant(proj) else 'ProjectCompact'
            flow.append(Paragraph(format_project_line(proj, ctx), ctx.styles[style_name]))

    if completed:
        completed_total = sum(get_funding_amount_billion(p) for p in completed)
        flow.append(Spacer(1, 4))
        completed_total_str = f"({ctx.fund_amount(completed_total)})" if completed_total > 0 else ""
        flow.append(Paragraph(f"<b>{ctx.labels['completed']}</b> {completed_total_str}", ctx.styles['Subsection']))
        for proj in completed:
            style_name = 'ProjectHighlight' if is_large_grant(proj) else 'ProjectCompact'
            flow.append(Paragraph(format_project_line(proj, ctx), ctx.styles[style_name]))

    if earlier:   # grants awarded before the window, kept for completeness
        yr, mo = ctx.grants_from.split('.')
        earlier_total = sum(get_funding_amount_billion(p) for p in earlier)
        flow.append(Spacer(1, 4))
        label = ctx.labels['earlier_grants'].format(ym=f"{yr}.{int(mo)}")
        flow.append(Paragraph(f"<b>{label}</b> ({ctx.fund_amount(earlier_total)})", ctx.styles['Subsection']))
        for proj in earlier:
            style_name = 'ProjectHighlight' if is_large_grant(proj) else 'ProjectCompact'
            flow.append(Paragraph(format_project_line(proj, ctx), ctx.styles[style_name]))

    return flow


SECTION_BUILDERS = [
    build_title,
    build_header,
    build_summary,
    build_interests,
    build_experience,
    build_education,
    build_awards,
    build_activities,
    build_publications,
    build_grants,
]


PERSONAL_INFO_PATH = SCRIPT_DIR / "personal_info.json"
PERSONAL_REQUIRED_KEYS = ['rrn', 'address', 'bank', 'account_number']


# Fallback: Priv_* environment variable, then macOS Keychain item of the same
# service name (~/.zshrc priv-set; values are no longer kept in the file)
PERSONAL_ENV_VARS = {
    'rrn': 'Priv_rrn',
    'address': 'Priv_address_h',  # home address; Priv_address_c is the office
    'bank': 'Priv_bank',
    'account_number': 'Priv_account',
}


def keychain_get(service):
    try:
        out = subprocess.run(
            ['security', 'find-generic-password', '-a', os.environ.get('USER', ''),
             '-s', service, '-w'],
            capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ''
    return out.stdout.rstrip('\n') if out.returncode == 0 else ''


def load_personal_info():
    """Personal values for the --personal variant: gitignored
    personal_info.json first, Priv_* environment variables as fallback.
    Fails loudly when any value is still missing."""
    info = {}
    if PERSONAL_INFO_PATH.exists():
        with open(PERSONAL_INFO_PATH, 'r', encoding='utf-8') as f:
            info = json.load(f)
    for key, env_var in PERSONAL_ENV_VARS.items():
        if not str(info.get(key, '')).strip():
            info[key] = os.environ.get(env_var, '') or keychain_get(env_var)
    missing = [k for k in PERSONAL_REQUIRED_KEYS if not str(info.get(k, '')).strip()]
    if missing:
        print(f"error: no personal info for {missing} — fill "
              f"{PERSONAL_INFO_PATH.name} or register in Keychain (priv-set) "
              f"{[PERSONAL_ENV_VARS[k] for k in missing]}", file=sys.stderr)
        sys.exit(1)
    return info


def generate_cv(lang='en', personal=False, doi_filter=None, pub_subtitle=None, suffix_extra='', grants_from=None, section_breaks=True, if_override=None):
    """Generate the CV PDF in the given language ('en' or 'ko').
    With personal=True, the header additionally carries the RRN, home address,
    and bank account from personal_info.json and the output file is suffixed
    '_personal' so the standard PDFs are never overwritten."""
    ensure_fonts_registered()
    OUTPUT_DIR.mkdir(exist_ok=True)

    data = load_cv_data()
    validate_inputs(data, lang)
    professor = data['professor']
    personal_info = load_personal_info() if personal else None

    ctx = CVContext(
        lang=lang,
        professor=professor,
        kod=professor.get('ko') or {},
        journals=data['journals'],
        projects=data['projects'],
        if_data=data['if_data'],
        labels=LABELS[lang],
        styles=create_styles(lang),
        personal=personal_info,
        doi_filter=doi_filter,
        pub_subtitle=pub_subtitle,
        grants_from=grants_from,
        section_breaks=section_breaks,
        if_override=if_override,
    )

    suffix = "_KR" if ctx.ko else ""
    if personal:
        suffix += "_personal"
    suffix += suffix_extra
    output_path = OUTPUT_DIR / f"{datetime.now().strftime('%Y%m%d')}_CV_HLee{suffix}.pdf"
    doc = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        rightMargin=1.5*cm,
        leftMargin=1.5*cm,
        topMargin=0.5*cm,
        bottomMargin=1.5*cm
    )

    story = []
    for build_section in SECTION_BUILDERS:
        story.extend(build_section(ctx))

    doc.build(story)
    print(f"PDF CV generated successfully: {output_path}")
    return output_path


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Generate AIMAP Lab CV PDFs.")
    parser.add_argument(
        '--personal', action='store_true',
        help="Korean CV with RRN/address/bank account from personal_info.json "
             "(output *_KR_personal.pdf); skips the standard PDFs.")
    parser.add_argument('--doi-list', help="text file of DOIs (one per line, optional ',inpress' flag; '#' comments) — "
                        "restricts the publication list to an application's recognition window")
    parser.add_argument('--pub-subtitle', help="subtitle for the publications section, e.g. '(2022.9-2026.9)'")
    parser.add_argument('--suffix', default='', help="extra output filename suffix, e.g. _Ajou")
    parser.add_argument('--lang', choices=['en', 'ko', 'both'], default='both')
    parser.add_argument('--no-section-breaks', action='store_true', help="do not start Publications / Research Grants on a new page")
    parser.add_argument('--grants-from', help="'YYYY.MM' — list only grants awarded on/after this month (e.g. 2021.09 for a 5-year window)")
    parser.add_argument('--if-override', help="JSON file {doi: 'IF x, JCR y%'} — per-paper IF text replacing IF.json (e.g. publication-year JCR)")
    args = parser.parse_args()

    doi_filter = None
    if args.doi_list:
        doi_filter = {}
        for line in open(args.doi_list, encoding='utf-8'):
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            parts = [x.strip() for x in line.split(',')]
            doi_filter[parts[0].lower()] = {x.lower() for x in parts[1:] if x}
    if_override = None
    if args.if_override:
        import json as _json
        if_override = {str(k).lower().strip(): v for k, v in _json.load(open(args.if_override, encoding='utf-8')).items()}

    if args.personal:
        generate_cv('ko', personal=True, section_breaks=not args.no_section_breaks)  # 개인정보 포함 한국어 이력서
    else:
        langs = ['en', 'ko'] if args.lang == 'both' else [args.lang]
        for lg in langs:
            generate_cv(lg, doi_filter=doi_filter, pub_subtitle=args.pub_subtitle, suffix_extra=args.suffix, grants_from=args.grants_from, section_breaks=not args.no_section_breaks, if_override=if_override)


if __name__ == "__main__":
    main()
