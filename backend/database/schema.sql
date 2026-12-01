
PRAGMA foreign_keys = ON;

-- 1. SETTLEMENTS
CREATE TABLE IF NOT EXISTS settlements (
    settlement_id INTEGER PRIMARY KEY AUTOINCREMENT,
    external_id TEXT UNIQUE,
    settlement_name TEXT NOT NULL,
    traditional_authority TEXT,
    latitude REAL,
    longitude REAL,
    risk_level TEXT CHECK (
        risk_level IN ('High', 'Medium', 'Low', 'Unknown')
    ) DEFAULT 'Unknown',
    source TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- 2. FLOOD ZONES
CREATE TABLE IF NOT EXISTS flood_zones (
    flood_zone_id INTEGER PRIMARY KEY AUTOINCREMENT,
    external_id TEXT UNIQUE,
    zone_name TEXT,
    risk_level TEXT NOT NULL CHECK (
        risk_level IN ('High', 'Medium', 'Low', 'Unknown')
    ),
    description TEXT,
    source TEXT,
    source_layer TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- 3. EVACUATION CENTRES
CREATE TABLE IF NOT EXISTS evacuation_centres (
    centre_id INTEGER PRIMARY KEY AUTOINCREMENT,
    external_id TEXT UNIQUE,
    centre_name TEXT NOT NULL,
    centre_type TEXT,
    latitude REAL,
    longitude REAL,
    location_description TEXT,
    source TEXT,
    verification_status TEXT NOT NULL DEFAULT 'Requires verification'
        CHECK (
            verification_status IN (
                'Verified suitable',
                'Requires verification',
                'Potentially flood-exposed'
            )
        ),
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- 4. CENTRE ASSESSMENTS
CREATE TABLE IF NOT EXISTS centre_assessments (
    assessment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    centre_id INTEGER NOT NULL,
    flood_exposure_status TEXT DEFAULT 'Not assessed',
    suitability_status TEXT DEFAULT 'Requires verification',
    assessment_notes TEXT,
    assessment_date DATETIME DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (centre_id)
        REFERENCES evacuation_centres(centre_id)
        ON DELETE CASCADE
);

-- 5. NEAREST CENTRE RESULTS
CREATE TABLE IF NOT EXISTS nearest_centre_results (
    result_id INTEGER PRIMARY KEY AUTOINCREMENT,
    settlement_id INTEGER NOT NULL,
    centre_id INTEGER NOT NULL,
    distance_km REAL,
    analysis_method TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (settlement_id)
        REFERENCES settlements(settlement_id)
        ON DELETE CASCADE,

    FOREIGN KEY (centre_id)
        REFERENCES evacuation_centres(centre_id)
        ON DELETE CASCADE
);

-- 6. ACCESSIBILITY RESULTS
CREATE TABLE IF NOT EXISTS accessibility_results (
    accessibility_id INTEGER PRIMARY KEY AUTOINCREMENT,
    settlement_id INTEGER NOT NULL,
    centre_id INTEGER NOT NULL,
    route_distance_km REAL,
    accessibility_status TEXT DEFAULT 'Not assessed',
    route_exposure_status TEXT DEFAULT 'Not assessed',
    analysis_notes TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (settlement_id)
        REFERENCES settlements(settlement_id)
        ON DELETE CASCADE,

    FOREIGN KEY (centre_id)
        REFERENCES evacuation_centres(centre_id)
        ON DELETE CASCADE
);

-- INDEXES FOR COMMON LOOKUPS
CREATE INDEX IF NOT EXISTS idx_settlement_name
ON settlements(settlement_name);

CREATE INDEX IF NOT EXISTS idx_settlement_risk
ON settlements(risk_level);

CREATE INDEX IF NOT EXISTS idx_centre_name
ON evacuation_centres(centre_name);

CREATE INDEX IF NOT EXISTS idx_centre_status
ON evacuation_centres(verification_status);

CREATE INDEX IF NOT EXISTS idx_assessment_centre
ON centre_assessments(centre_id);
