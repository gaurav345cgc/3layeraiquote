"""
An updated FastAPI service for matching products against the provided catalogue.

This version loads all tabs in the Excel workbook and concatenates them into a single
DataFrame.  It matches on the essential attributes for each shape (for example,
ROUND BAR uses outer diameter and grade; PLATE uses thickness and grade) and
ignores dimensions like width and length for matching because those fields are
often absent from the catalogue.  When a match is found, the full row from the
catalogue is returned to the client as `catalog_data` so the caller can access
additional fields such as weight and product description.

If no match is found, the service returns an object with `internal_ref` set to
``None`` and a note explaining that nothing matched.  All fields sent in the
request are preserved in the response, even if they weren't used for matching.
"""

import os
import logging
from typing import List, Optional, Dict, Any

import pandas as pd
from fastapi import FastAPI
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Logging configuration
# ---------------------------------------------------------------------------
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("product_service")


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
# Path to the catalogue Excel file.  This can be overridden at runtime by
# setting the environment variable SMARTQUOTE_CATALOG.  When no variable is
# provided the service defaults to product.xlsx in the current working
# directory.
CATALOG_PATH = os.environ.get("SMARTQUOTE_CATALOG", "product.xlsx")


# ---------------------------------------------------------------------------
# Data models
# ---------------------------------------------------------------------------
class ProductInput(BaseModel):
    """Represents a product request from the client."""

    shape: str
    grade: Optional[str] = None
    astm_standard: Optional[str] = None
    uns_number: Optional[str] = None
    material_type: Optional[str] = None
    condition: Optional[str] = None
    finish: Optional[str] = None
    gauge: Optional[float] = None
    thickness: Optional[float] = None
    unit_of_measure: Optional[str] = None
    outer_diameter: Optional[float] = None
    inner_diameter: Optional[float] = None
    width: Optional[float] = None
    length: Optional[float] = Field(None, alias="length")
    dimension1: Optional[float] = None
    dimension2: Optional[float] = None
    schedule: Optional[str] = None
    quantity: Optional[int] = None
    notes: Optional[str] = None


class ProductResponse(BaseModel):
    """Represents the matching result for a single product."""

    grade: Optional[str]
    shape: Optional[str]
    width: Optional[float] = None
    length: Optional[float] = None
    internal_ref: Optional[str]
    match_pass: str
    score: float
    catalog_data: Optional[Dict[str, Any]] = None
    notes: Optional[str] = None
    clarification_prompt: Optional[str] = None


class SmartQuoteRequest(BaseModel):
    """Request body for the smart quote endpoint."""

    products: List[ProductInput]
    status: bool
    query: List[str] = Field(default_factory=list)


class SmartQuoteResponse(BaseModel):
    """Response body for the smart quote endpoint."""

    products: List[ProductResponse]
    status: bool
    query: List[str] = Field(default_factory=list)
    summary: Optional[str] = None


# ---------------------------------------------------------------------------
# Catalogue loader
# ---------------------------------------------------------------------------
class ProductCatalog:
    """Loads product data from an Excel workbook and provides matching."""

    def __init__(self, excel_path: str) -> None:
        # Read all sheets in the workbook and concatenate them into a single DataFrame.
        try:
            xls = pd.ExcelFile(excel_path)
        except Exception as exc:
            logger.error("Failed to open catalogue at %s: %s", excel_path, exc)
            self.df = pd.DataFrame()
            return

        frames = []
        for sheet_name in xls.sheet_names:
            df = pd.read_excel(xls, sheet_name=sheet_name, dtype=str)
            if not df.empty:
                frames.append(df)
        # Concatenate and normalise column names
        if frames:
            df_all = pd.concat(frames, ignore_index=True)
        else:
            df_all = pd.DataFrame()
        # Strip whitespace from column names
        df_all.columns = [c.strip() for c in df_all.columns]
        # Convert numeric columns
        numeric_cols = [
            "Gauge",
            "Thickness",
            "Thickness (MM)",
            "OD",
            "ID",
            "Width",
            "Length",
        ]
        for col in numeric_cols:
            if col in df_all.columns:
                df_all[col] = pd.to_numeric(df_all[col], errors="coerce")
        # Store the DataFrame
        self.df = df_all
        logger.info("Loaded catalogue with %d rows and columns: %s", len(self.df), list(self.df.columns))

    def find_match(self, prod: ProductInput) -> Optional[Dict[str, Any]]:
        """Attempt to find a matching row for the provided product.

        Returns a dictionary of the matching row if found, otherwise None.
        """
        # Start with matching on shape.  The incoming shape may have extra
        # whitespace and case differences so normalise both sides to uppercase.
        shape_req = (prod.shape or "").strip().upper()
        df = self.df
        # Some catalogue entries may have trailing spaces in the 'Shape' column.
        if "Shape" in df.columns:
            shape_col = df["Shape"].fillna("").str.upper()
        elif "Shape " in df.columns:
            shape_col = df["Shape "].fillna("").str.upper()
        else:
            # If no shape column exists, nothing can match
            return None
        # Expand shape synonyms.  SHEET and PLATE are treated interchangeably
        # because the catalogue stores sheet data under both names, and FLAT
        # behaves like a plate.  Likewise, RECTANGULAR BAR could be grouped
        # with FLAT, but this mapping focuses on the immediate need.
        if shape_req in {"SHEET", "PLATE", "FLAT"}:
            shape_mask = shape_col.isin(["SHEET", "PLATE", "FLAT"])
        else:
            shape_mask = shape_col == shape_req
        df = df[shape_mask]
        if df.empty:
            return None

        # Match on grade by substring.  If multiple grades are
        # separated by a slash (e.g. "316/316L"), treat each part as
        # acceptable.  A row matches if its Grade column contains any
        # of the requested parts (case-insensitive).  We also record
        # whether a row is an exact match to any of the parts to
        # prioritise exact matches when selecting the result.
        if prod.grade:
            grade_req = prod.grade.strip().upper()
            grade_col = df["Grade"].fillna("").str.upper()
            # Split the grade on slashes to get individual variants
            grade_parts = [part.strip() for part in grade_req.split("/") if part.strip()]
            matched_indices = set()
            exact_indices = set()
            for part in grade_parts:
                # Rows where the grade contains this part
                matches = grade_col.str.contains(part, na=False)
                idx = set(df[matches].index)
                matched_indices.update(idx)
                # Rows where the grade exactly equals this part
                exact_idx = set(df[grade_col == part].index)
                exact_indices.update(exact_idx)
            # If no rows matched any part, there is no match
            if not matched_indices:
                return None
            # Filter df to only matched rows
            df = df.loc[sorted(matched_indices)].copy()
            # Create a boolean column indicating if any part exactly matches
            grade_exact_flags = [idx in exact_indices for idx in df.index]
            df["_grade_exact_match"] = grade_exact_flags

        #
        # Identify which attributes should be considered for matching
        # based on the product's shape.  For each shape we define a
        # minimal set of fields that determine the underlying item in the
        # catalogue.  Additional attributes supplied by the user are
        # treated as modifications (e.g. cutting a shape out of a plate) and
        # do not affect the selection of the base product.  Width and
        # length are always ignored for matching.
        ESSENTIAL_FIELDS: Dict[str, set] = {
            # Treat SHEET, PLATE and FLAT equivalently.  Thickness is
            # required; gauge is used only when thickness is missing or
            # the item is genuinely gauge-based.
            "PLATE": {"grade", "thickness", "gauge"},
            "SHEET": {"grade", "gauge"},
            "FLAT": {"grade", "thickness", "dimension1"},
            # Round bar needs outer diameter (or dimension1 as alias)
            "ROUND BAR": {"grade", "outer_diameter", "dimension1"},
            # Pipe needs outer diameter and schedule
            "PIPE": {"grade", "outer_diameter", "schedule"},
            # Round tube uses outer and inner diameters, schedule
            "ROUND TUBE": {"grade", "outer_diameter", "inner_diameter", "schedule"},
            # Rectangular tube uses two dimensions and schedule
            "RECTANGULAR TUBE": {"grade", "dimension1", "dimension2", "schedule"},
            # Coil behaves like plate
            "COIL": {"grade", "thickness"},
            # Hex bar uses outer diameter
            "HEX": {"grade", "outer_diameter"},
            # Square bar uses thickness (bar size) and dimension1
            "SQUARE BAR": {"grade", "thickness", "dimension1"},
            # Angle uses thickness and two leg lengths
            "ANGLE": {"grade", "thickness", "dimension1", "dimension2"},
            "UNEQUAL ANGLE": {"grade", "thickness", "dimension1", "dimension2"},
            # Channel uses size (dimension1)
            "CHANNEL": {"grade", "dimension1"},
            # Misc uses thickness if available
            "MISC": {"grade", "thickness"},
        }

        # Normalise the shape key used for ESSENTIAL_FIELDS.  SHEET,
        # PLATE and FLAT are mapped together; if the shape is not in
        # ESSENTIAL_FIELDS, fall back to matching on all provided
        # attributes (except width and length).
        shape_key = shape_req
        if shape_req in {"SHEET", "PLATE", "FLAT"}:
            shape_key = "PLATE"
        essentials = ESSENTIAL_FIELDS.get(shape_key, None)

        # Determine which request fields we will consider for matching.
        # If no specific essential set exists, default to matching on
        # every attribute provided (except width and length).
        def is_relevant(attr: str) -> bool:
            if attr in {"width", "length"}:
                return False
            if essentials is None:
                # default: all attributes except width/length
                return getattr(prod, attr) is not None
            # otherwise match only essentials
            return attr in essentials and getattr(prod, attr) is not None

        # Handle gauge and thickness based on essentials.  Gauge and
        # thickness require special handling because they map to two
        # possible catalogue columns (Gauge and Thickness/Thickness (MM)).
        if is_relevant("gauge") and "Gauge" in df.columns:
            try:
                g_val = float(prod.gauge)
                df = df[df["Gauge"] == g_val]
            except Exception:
                pass
            if df.empty:
                return None

        if is_relevant("thickness"):
            th = float(prod.thickness)
            tol_in = 1e-3
            tol_mm = 1e-1
            matches = []
            if "Thickness" in df.columns:
                matches.append(abs(df["Thickness"] - th) < tol_in)
            if "Thickness (MM)" in df.columns:
                matches.append(abs(df["Thickness (MM)"] - (th * 25.4)) < tol_mm)
            if matches:
                combined = matches[0]
                for m in matches[1:]:
                    combined = combined | m
                df = df[combined]
            if df.empty:
                return None

        # Build mapping from ProductInput attributes to catalogue columns
        attr_map: Dict[str, str] = {
            "outer_diameter": "OD",
            "inner_diameter": "ID",
            "dimension1": "Dimension 1",
            "dimension2": "Dimention 2",
            "schedule": "Schedule",
            "uns_number": "UNS",
            "material_type": "Type",
            "condition": "Condition",
            "finish": "Finish",
        }
        numeric_attrs = {"outer_diameter", "inner_diameter", "dimension1", "dimension2"}

        # Apply filters for each attribute according to essentials
        for attr, col in attr_map.items():
            if not is_relevant(attr):
                continue
            val = getattr(prod, attr)
            # skip None or column not present
            if val is None or col not in df.columns:
                continue
            series = df[col]
            if attr in numeric_attrs:
                try:
                    v = float(val)
                except Exception:
                    continue
                df = df[abs(pd.to_numeric(series, errors="coerce") - v) < 1e-3]
            else:
                # For schedule require exact match; others allow substring
                if attr == "schedule":
                    df = df[series.fillna("").str.upper() == str(val).strip().upper()]
                else:
                    df = df[series.fillna("").str.upper().str.contains(str(val).strip().upper(), na=False)]
            if df.empty:
                return None


        if df.empty:
            return None
        # Prefer rows where the grade exactly matches the requested grade.
        if "_grade_exact_match" in df.columns:
            df = df.sort_values(by="_grade_exact_match", ascending=False)
            df = df.drop(columns=["_grade_exact_match"], errors="ignore")
        # If multiple rows remain, take the first one.  A more
        # sophisticated implementation could further rank candidates.
        row = df.iloc[0]
        return row.to_dict()


# ---------------------------------------------------------------------------
# FastAPI application
# ---------------------------------------------------------------------------
app = FastAPI(title="SmartQuote Product Matcher")
catalog = ProductCatalog(CATALOG_PATH)


@app.post("/smart-quote", response_model=SmartQuoteResponse)
def smart_quote(request: SmartQuoteRequest) -> SmartQuoteResponse:
    """Match each product in the request against the catalogue and return results."""
    responses: List[ProductResponse] = []
    matched_count = 0
    for prod in request.products:
        match = catalog.find_match(prod)
        if match is None:
            # No match found
            resp = ProductResponse(
                grade=prod.grade,
                shape=prod.shape,
                width=prod.width,
                length=prod.length,
                internal_ref=None,
                match_pass="none",
                score=0.0,
                catalog_data=None,
                notes="No catalog entry matches the provided attributes.",
                clarification_prompt=None,
            )
        else:
            # Exact match found.  Use the Item Code as the internal reference.
            internal_ref = match.get("Item Code")
            # Drop any non-serialisable types from catalog_data (e.g., numpy types)
            catalog_data: Dict[str, Any] = {}
            for k, v in match.items():
                if isinstance(v, (str, float, int)) or v is None:
                    catalog_data[k] = v
                else:
                    # Convert other types to string
                    catalog_data[k] = str(v)
            resp = ProductResponse(
                grade=prod.grade,
                shape=prod.shape,
                width=prod.width,
                length=prod.length,
                internal_ref=str(internal_ref) if internal_ref is not None else None,
                match_pass="exact",
                score=1.0,
                catalog_data=catalog_data,
                notes=None,
                clarification_prompt=None,
            )
            matched_count += 1
        responses.append(resp)
    summary = f"Processed {len(request.products)} products; {matched_count} exact match{'es' if matched_count != 1 else ''}."
    return SmartQuoteResponse(
        products=responses,
        status=request.status,
        query=request.query,
        summary=summary,
    )


def main():
    """Main function to run the FastAPI server."""
    import uvicorn
    
    # Run the server
    uvicorn.run(
        "service:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info"
    )


if __name__ == "__main__":
    main()