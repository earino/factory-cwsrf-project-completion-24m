from __future__ import annotations

import calendar
import json
import math
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

import pandas as pd

from source_io import fetch


BASE_URL = 'https://services.arcgis.com/cJ9YHowT8TU7DUyn/ArcGIS/rest/services/CWSRF_Projects_County_and_PR_Centroids/FeatureServer/0/query'

SOURCE_FIELDS = [
    'OBJECTID',
    'EPA_TRACKING_NO',
    'STATE_NAME',
    'REGION_NAME',
    'INIT_AGREE_DATE',
    'P_END',
    'P_NEED_CAT',
    'PROJ_POP',
    'INIT_AGREE_AMT',
    'ASSISTANCE_TYPE',
    'INTEREST_RATE',
    'REPAYMENT_PERIOD',
    'HARDSHIP',
    'ADD_SUB',
    'TOTAL_PROJ_GPR',
    'COMPLIANCEOBJECTIVE',
    'AFFECTEDWATERBODYSTATUS',
    'PROTECT_WATERUSE',
    'RESTORE_WATERUSE',
    'NPDES_PERMITNUMBER',
    'COUNTY',
    'HUC12',
    'CONDUIT_FINANCE',
    'PROGRAMMATIC_FINANCE',
    'IS_LINKED',
    'STATEAMT',
    'LOCALAMT',
    'FEDERALAMT',
]

WHERE = "INIT_AGREE_DATE >= DATE '2020-07-01' AND INIT_AGREE_DATE < DATE '2023-07-01'"

ID_COL = 'epa_tracking_no'
TIME_COL = 'init_agree_date'
TARGET_COL = 'completed_24m'

FEATURE_COLUMNS = [
    'init_agree_amt',
    'p_need_cat',
    'proj_pop',
    'state_name',
    'region_name',
    'assistance_type',
    'interest_rate',
    'repayment_period',
    'hardship',
    'add_sub',
    'total_proj_gpr',
    'complianceobjective',
    'affectedwaterbodystatus',
    'protect_wateruse',
    'restore_wateruse',
    'npdes_permitnumber',
    'county',
    'huc12',
    'non_srf_cofunding',
]

OUTPUT_COLUMNS = [ID_COL, TIME_COL, TARGET_COL] + FEATURE_COLUMNS

SPLIT_WINDOWS = {
    'train': (date(2020, 7, 1), date(2021, 7, 1)),
    'eval': (date(2021, 7, 1), date(2022, 7, 1)),
    'holdout': (date(2022, 7, 1), date(2023, 7, 1)),
}

ALLOWED_ASSISTANCE = {'LOAN', 'GRANT', 'LOAN AND GRANT'}
NO_VALUES = {'NO'}


def _bounded(value, limit=4000):
    text = str(value)
    return text if len(text) <= limit else text[:limit - 3] + '...'


def _fail(message):
    raise AssertionError(_bounded(message))


def _add_check(checks, check, observed, expected, passed, kind=None):
    item = {
        'check': check,
        'observed': observed,
        'expected': expected,
        'passed': bool(passed),
    }
    if kind is not None:
        item['kind'] = kind
    checks.append(item)
    return item


def _is_present(value):
    if value is None:
        return False
    if isinstance(value, float) and math.isnan(value):
        return False
    text = str(value).strip()
    return text != '' and text.lower() != 'nan'


def _looks_numeric(text):
    candidate = text[1:] if text.startswith('-') else text
    if candidate.count('.') > 1:
        return False
    return candidate.replace('.', '', 1).isdigit()


def parse_date(value):
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            stamp = float(value)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(stamp):
            return None
        if abs(stamp) > 100000000000:
            stamp = stamp / 1000.0
        try:
            return datetime.fromtimestamp(stamp, tz=timezone.utc).date()
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    if not text:
        return None
    if _looks_numeric(text):
        return parse_date(float(text))
    try:
        if 'T' in text or ' ' in text:
            return datetime.fromisoformat(text.replace('Z', '+00:00')).date()
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def add_months(day, months):
    total = day.year * 12 + day.month - 1 + months
    year, month_index = divmod(total, 12)
    month = month_index + 1
    last = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last))


def to_number(value):
    if value is None or isinstance(value, bool):
        return math.nan
    if isinstance(value, (int, float)):
        try:
            number = float(value)
        except (TypeError, ValueError):
            return math.nan
        return number if math.isfinite(number) else math.nan
    text = str(value).strip()
    if not text or text.lower() in {'null', 'none', 'n/a', 'na', 'nan'}:
        return math.nan
    text = text.replace(',', '').replace('$', '').replace('%', '')
    try:
        number = float(text)
    except ValueError:
        return math.nan
    return number if math.isfinite(number) else math.nan


def clean_text(value):
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    text = str(value).strip()
    if not text or text.lower() == 'nan':
        return None
    return text


def normalise_code(value):
    text = clean_text(value)
    return text.upper() if text is not None else None


def split_for(day):
    if day is None:
        return None
    if date(2020, 7, 1) <= day < date(2021, 7, 1):
        return 'train'
    if date(2021, 7, 1) <= day < date(2022, 7, 1):
        return 'eval'
    if date(2022, 7, 1) <= day < date(2023, 7, 1):
        return 'holdout'
    return None


def _fetch_page(cache, offset):
    params = {
        'where': WHERE,
        'outFields': ','.join(SOURCE_FIELDS),
        'returnGeometry': 'false',
        'f': 'json',
        'orderByFields': 'OBJECTID',
        'resultRecordCount': '2000',
        'resultOffset': str(offset),
    }
    url = BASE_URL + '?' + urlencode(params)
    path = fetch(url, cache, 'cwsrf_page_' + str(offset).zfill(6) + '.json')
    with open(path, 'r', encoding='utf-8') as handle:
        payload = json.load(handle)
    if 'error' in payload:
        _fail('ArcGIS query error at offset ' + str(offset) + ': ' + str(payload['error'])[:2000])
    features = payload.get('features')
    if not isinstance(features, list):
        _fail('ArcGIS response at offset ' + str(offset) + ' has no features list; keys observed: ' + str(sorted(payload.keys())))
    return payload, features, url, str(path)


def build(output: Path, cache: Path) -> list[dict]:
    output = Path(output)
    cache = Path(cache)
    output.mkdir(parents=True, exist_ok=True)
    (output / 'public').mkdir(parents=True, exist_ok=True)
    (output / 'private').mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)

    checks = []
    rows = []
    observed_fields = set()
    page_sizes = []
    selected_urls = []
    offset = 0
    for _page in range(20):
        payload, features, url, _path = _fetch_page(cache, offset)
        for info in payload.get('fields', []) or []:
            if isinstance(info, dict) and info.get('name'):
                observed_fields.add(str(info['name']))
        for feature in features:
            if not isinstance(feature, dict):
                continue
            attrs = feature.get('attributes')
            if isinstance(attrs, dict):
                observed_fields.update(str(key) for key in attrs.keys())
                rows.append(attrs)
        page_sizes.append(len(features))
        selected_urls.append(url)
        if len(features) < 2000:
            break
        offset += 2000
    else:
        _fail('Pagination exceeded 20 pages; page sizes observed: ' + str(page_sizes))

    _add_check(
        checks,
        'ArcGIS pages returned without an error object',
        'page_count ' + str(len(page_sizes)) + '; page_sizes ' + str(page_sizes),
        'at least one features list and no error object',
        len(page_sizes) > 0,
    )

    missing_fields = [name for name in SOURCE_FIELDS if name not in observed_fields]
    _add_check(
        checks,
        'Required source field names are present in the query response',
        'observed_headers ' + str(sorted(observed_fields)) + '; missing_names ' + str(missing_fields) + '; selected_source ' + str(selected_urls[:1]),
        'all requested fields present: ' + str(SOURCE_FIELDS),
        len(missing_fields) == 0,
    )
    if missing_fields:
        _fail(
            'Required source field check failed; observed_headers '
            + str(sorted(observed_fields))
            + '; missing_names '
            + str(missing_fields)
            + '; selected_archive_member not_an_archive; selected_source '
            + str(selected_urls[:1])
        )

    if not rows:
        _fail('No rows returned from the CWSRF feature service; selected_source ' + str(selected_urls[:1]))

    raw = pd.DataFrame.from_records(rows, columns=SOURCE_FIELDS)
    raw_count = len(raw)

    def example_row(tracking):
        matches = raw[raw['EPA_TRACKING_NO'].astype(str).str.strip() == tracking]
        return matches.iloc[0] if len(matches) else None

    tx = example_row('CW-TX-1325163')
    oh = example_row('CW-OH-1329123')
    tx_ok = (
        tx is not None
        and parse_date(tx['INIT_AGREE_DATE']) == date(2022, 3, 9)
        and abs(to_number(tx['INIT_AGREE_AMT']) - 12707000.0) < 0.001
        and 'Centralized Wastewater Treatment - Secondary Treatment' in str(tx['P_NEED_CAT'])
    )
    oh_ok = (
        oh is not None
        and parse_date(oh['INIT_AGREE_DATE']) == date(2022, 3, 10)
        and parse_date(oh['P_END']) == date(2023, 11, 30)
    )
    _add_check(
        checks,
        'Documented example agreements parse to the expected values',
        'CW-TX-1325163 present ' + str(tx is not None) + '; CW-OH-1329123 present ' + str(oh is not None),
        'both example rows present; INIT_AGREE_DATE 2022-03-09 and 2022-03-10; TX amount 12707000 and need category Centralized Wastewater Treatment - Secondary Treatment; OH P_END 2023-11-30',
        tx_ok and oh_ok,
    )
    if not (tx_ok and oh_ok):
        _fail(
            'Documented example check failed; TX observed '
            + str(None if tx is None else (tx['INIT_AGREE_DATE'], tx['INIT_AGREE_AMT'], tx['P_NEED_CAT']))
            + '; OH observed '
            + str(None if oh is None else (oh['INIT_AGREE_DATE'], oh['P_END']))
        )

    raw['_init'] = raw['INIT_AGREE_DATE'].map(parse_date)
    raw['_p_end'] = raw['P_END'].map(parse_date)
    raw['_assist'] = raw['ASSISTANCE_TYPE'].map(normalise_code)
    raw['_conduit'] = raw['CONDUIT_FINANCE'].map(normalise_code)
    raw['_programmatic'] = raw['PROGRAMMATIC_FINANCE'].map(normalise_code)
    raw['_linked'] = raw['IS_LINKED'].map(normalise_code)
    raw['_state'] = raw['STATE_NAME'].map(clean_text)
    raw['_need'] = raw['P_NEED_CAT'].map(clean_text)
    raw['_amount'] = raw['INIT_AGREE_AMT'].map(to_number)
    raw['_id'] = raw['EPA_TRACKING_NO'].map(clean_text)
    raw['_objectid'] = raw['OBJECTID'].map(to_number)

    parsed_dates = int(raw['_init'].notna().sum())
    _add_check(
        checks,
        'INIT_AGREE_DATE parses to a date for every returned row',
        'parsed ' + str(parsed_dates) + ' of ' + str(raw_count),
        'all returned rows have a parseable INIT_AGREE_DATE',
        parsed_dates == raw_count,
    )
    if parsed_dates != raw_count:
        _fail('INIT_AGREE_DATE parsing coverage failed; parsed ' + str(parsed_dates) + ' of ' + str(raw_count) + '; selected_source ' + str(selected_urls[:1]))

    p_end_present = int(raw['P_END'].map(_is_present).sum())
    p_end_parsed = int(raw['_p_end'].notna().sum())
    _add_check(
        checks,
        'Non-null P_END values parse to dates',
        'non_null ' + str(p_end_present) + '; parsed ' + str(p_end_parsed),
        'every non-null P_END parses to a date; null is allowed',
        p_end_parsed == p_end_present,
    )
    if p_end_parsed != p_end_present:
        _fail('P_END parsing coverage failed; non_null ' + str(p_end_present) + '; parsed ' + str(p_end_parsed))

    work = raw.copy()
    in_window = work['_init'].map(lambda day: day is not None and date(2020, 7, 1) <= day < date(2023, 7, 1))
    outside_window = int((~in_window).sum())
    work = work[in_window].copy()
    _add_check(
        checks,
        'Rows outside the frozen INIT_AGREE_DATE window are excluded',
        'excluded ' + str(outside_window),
        'frozen window is 2020-07-01 through 2023-06-30; excluded rows recorded',
        True,
    )

    assist_ok = work['_assist'].isin(ALLOWED_ASSISTANCE)
    assist_excluded = int((~assist_ok).sum())
    work = work[assist_ok].copy()
    _add_check(
        checks,
        'Rows with other assistance types are excluded',
        'excluded ' + str(assist_excluded),
        'frozen population allows Loan, Grant, Loan and Grant; other codes recorded and excluded',
        True,
    )

    flags_ok = work['_conduit'].isin(NO_VALUES) & work['_programmatic'].isin(NO_VALUES) & work['_linked'].isin(NO_VALUES)
    flags_excluded = int((~flags_ok).sum())
    work = work[flags_ok].copy()
    _add_check(
        checks,
        'Conduit, programmatic and linked agreements are excluded',
        'excluded ' + str(flags_excluded),
        'frozen population requires CONDUIT_FINANCE, PROGRAMMATIC_FINANCE and IS_LINKED each No',
        True,
    )

    state_ok = work['_state'].notna()
    state_excluded = int((~state_ok).sum())
    work = work[state_ok].copy()
    _add_check(
        checks,
        'Rows with missing state are excluded',
        'excluded ' + str(state_excluded),
        'non-null STATE_NAME required by the frozen population',
        True,
    )

    need_ok = work['_need'].notna()
    need_excluded = int((~need_ok).sum())
    work = work[need_ok].copy()
    _add_check(
        checks,
        'Rows with missing project need category are excluded',
        'excluded ' + str(need_excluded),
        'non-null P_NEED_CAT required by the frozen population',
        True,
    )

    amount_ok = work['_amount'] > 0
    amount_excluded = int((~amount_ok).sum())
    work = work[amount_ok].copy()
    _add_check(
        checks,
        'Rows with non-positive initial agreement amounts are excluded',
        'excluded ' + str(amount_excluded),
        'INIT_AGREE_AMT greater than zero required by the frozen population',
        True,
    )

    inconsistent_end = pd.Series(
        [
            p is not None and i is not None and p < i
            for p, i in zip(work['_p_end'], work['_init'])
        ],
        index=work.index,
    )
    inconsistent_count = int(inconsistent_end.sum())
    work = work[~inconsistent_end].copy()
    _add_check(
        checks,
        'Rows with P_END earlier than INIT_AGREE_DATE are excluded',
        'excluded ' + str(inconsistent_count),
        'inconsistent completion dates are excluded by the frozen population; count recorded',
        True,
    )

    missing_ids = int(work['_id'].isna().sum())
    if missing_ids:
        _fail('Eligible rows missing EPA_TRACKING_NO: ' + str(missing_ids))
    work = work[work['_id'].notna()].copy()

    work = work.sort_values(['_objectid'], kind='mergesort', na_position='last')
    before_dedupe = len(work)
    work = work.drop_duplicates(subset=['_id'], keep='first').copy()
    duplicates_removed = before_dedupe - len(work)
    _add_check(
        checks,
        'Agreement IDs are deduplicated keeping the lowest OBJECTID',
        'before ' + str(before_dedupe) + '; after ' + str(len(work)) + '; removed ' + str(duplicates_removed),
        'one row per EPA_TRACKING_NO; lowest OBJECTID retained',
        True,
    )

    work['_cutoff'] = work['_init'].map(lambda day: add_months(day, 24))
    work['_label'] = [
        1 if (p is not None and i is not None and p >= i and p <= c) else 0
        for p, i, c in zip(work['_p_end'], work['_init'], work['_cutoff'])
    ]
    work['_split'] = work['_init'].map(split_for)

    split_counts = {name: int((work['_split'] == name).sum()) for name in SPLIT_WINDOWS}
    _add_check(
        checks,
        'Each fixed chronological split is nonempty',
        'split_counts ' + str(split_counts),
        'train, eval and holdout each contain rows',
        all(value > 0 for value in split_counts.values()),
    )
    if not all(value > 0 for value in split_counts.values()):
        _fail('Split coverage failed; split_counts ' + str(split_counts))

    window_ok = True
    for name, (start, end) in SPLIT_WINDOWS.items():
        part = work[work['_split'] == name]
        if part.empty:
            window_ok = False
            continue
        window_ok = window_ok and bool((part['_init'] >= start).all()) and bool((part['_init'] < end).all())
    _add_check(
        checks,
        'Split dates fall inside the fixed half-open windows',
        'window_ok ' + str(window_ok),
        'train 2020-07-01 to 2021-07-01; eval 2021-07-01 to 2022-07-01; holdout 2022-07-01 to 2023-07-01',
        window_ok,
    )
    if not window_ok:
        _fail('Split window check failed; split_counts ' + str(split_counts))

    out = pd.DataFrame(index=work.index)
    out[ID_COL] = work['_id'].astype(str)
    out[TIME_COL] = work['_init'].map(lambda day: day.isoformat())
    out[TARGET_COL] = work['_label'].astype(int)
    out['init_agree_amt'] = work['_amount']
    out['p_need_cat'] = work['_need']
    out['proj_pop'] = work['PROJ_POP'].map(to_number)
    out['state_name'] = work['_state']
    out['region_name'] = work['REGION_NAME'].map(clean_text)
    out['assistance_type'] = work['ASSISTANCE_TYPE'].map(clean_text)
    out['interest_rate'] = work['INTEREST_RATE'].map(to_number)
    out['repayment_period'] = work['REPAYMENT_PERIOD'].map(to_number)
    out['hardship'] = work['HARDSHIP'].map(clean_text)
    out['add_sub'] = work['ADD_SUB'].map(clean_text)
    out['total_proj_gpr'] = work['TOTAL_PROJ_GPR'].map(to_number)
    out['complianceobjective'] = work['COMPLIANCEOBJECTIVE'].map(clean_text)
    out['affectedwaterbodystatus'] = work['AFFECTEDWATERBODYSTATUS'].map(clean_text)
    out['protect_wateruse'] = work['PROTECT_WATERUSE'].map(clean_text)
    out['restore_wateruse'] = work['RESTORE_WATERUSE'].map(clean_text)
    out['npdes_permitnumber'] = work['NPDES_PERMITNUMBER'].map(clean_text)
    out['county'] = work['COUNTY'].map(clean_text)
    out['huc12'] = work['HUC12'].map(clean_text)
    state_amt = work['STATEAMT'].map(to_number)
    local_amt = work['LOCALAMT'].map(to_number)
    federal_amt = work['FEDERALAMT'].map(to_number)
    out['non_srf_cofunding'] = [
        float(a + b + c)
        if (not math.isnan(a) and not math.isnan(b) and not math.isnan(c))
        else math.nan
        for a, b, c in zip(state_amt, local_amt, federal_amt)
    ]
    out = out[OUTPUT_COLUMNS].copy()

    target_values = sorted(out[TARGET_COL].unique().tolist())
    _add_check(
        checks,
        'Target values are binary',
        'values ' + str(target_values),
        'subset of 0 and 1',
        set(target_values).issubset({0, 1}),
    )

    label_ok = True
    for p, i, c, y in zip(work['_p_end'], work['_init'], work['_cutoff'], work['_label']):
        if y == 1:
            label_ok = label_ok and p is not None and i is not None and p >= i and p <= c
        else:
            label_ok = label_ok and (p is None or c is None or p > c)
    _add_check(
        checks,
        'Labels follow the 24-calendar-month completion rule',
        'label_rule_ok ' + str(label_ok),
        'label 1 only when P_END is present between INIT_AGREE_DATE and its 24-month cutoff; label 0 when missing or later',
        label_ok,
    )
    if not label_ok:
        _fail('Label rule check failed')

    after_horizon = pd.Series(
        [
            (p is None) or (c is not None and p > c)
            for p, c in zip(work['_p_end'], work['_cutoff'])
        ],
        index=work.index,
    )
    mapped_zero = bool((work.loc[after_horizon, '_label'] == 0).all())
    _add_check(
        checks,
        'Missing or post-horizon P_END maps to label 0',
        'rows ' + str(int(after_horizon.sum())) + '; all_zero ' + str(mapped_zero),
        'missing P_END and P_END later than the 24-month cutoff are negative',
        mapped_zero,
    )

    duplicate_ids = int(out[ID_COL].duplicated().sum())
    _add_check(
        checks,
        'Stable agreement IDs are unique across all splits',
        'duplicates ' + str(duplicate_ids),
        'zero duplicate EPA_TRACKING_NO values',
        duplicate_ids == 0,
    )

    coverage = {column: int(out[column].notna().sum()) for column in FEATURE_COLUMNS}
    empty_features = [column for column, count in coverage.items() if count == 0]
    _add_check(
        checks,
        'Every declared feature has at least one non-null value',
        'coverage ' + str(coverage),
        'each feature count greater than zero; missing values remain empty and are not filled with zero',
        len(empty_features) == 0,
    )
    if empty_features:
        _fail('Declared feature coverage failed; empty_features ' + str(empty_features) + '; coverage ' + str(coverage))

    positives = int(out[TARGET_COL].sum())
    _add_check(
        checks,
        'Both target classes are present',
        'positives ' + str(positives) + '; rows ' + str(len(out)),
        'zero less than positives less than rows',
        0 < positives < len(out),
    )

    _add_check(
        checks,
        'Outcome horizon uses calendar-month arithmetic on day-resolution UTC dates',
        'sample_2020_02_29_cutoff ' + add_months(date(2020, 2, 29), 24).isoformat(),
        '24 calendar months after INIT_AGREE_DATE; leap day clamps to 2022-02-28; not 730 days',
        add_months(date(2020, 2, 29), 24) == date(2022, 2, 28),
        kind='unit',
    )

    split_outputs = {
        'train': output / 'public' / 'train.csv',
        'eval': output / 'public' / 'eval.csv',
        'holdout': output / 'private' / 'holdout.csv',
    }
    for name, path in split_outputs.items():
        part = out[work['_split'] == name].copy()
        part = part.sort_values([TIME_COL, ID_COL], kind='mergesort')
        part = part[OUTPUT_COLUMNS]
        part.to_csv(path, index=False, columns=OUTPUT_COLUMNS, na_rep='')

    headers = {}
    for name, path in split_outputs.items():
        headers[name] = pd.read_csv(path, nrows=0).columns.tolist()
    header_ok = all(value == OUTPUT_COLUMNS for value in headers.values())
    _add_check(
        checks,
        'All three split files use the identical declared columns',
        'headers ' + str(headers),
        'exact columns ' + str(OUTPUT_COLUMNS),
        header_ok,
    )
    if not header_ok:
        _fail('Header check failed; headers ' + str(headers))

    _add_check(
        checks,
        'Constructed rows are assigned to exactly one split',
        'assigned ' + str(sum(split_counts.values())) + '; rows ' + str(len(out)),
        'every row belongs to one of the three fixed windows',
        sum(split_counts.values()) == len(out),
    )

    failed = [item for item in checks if not item['passed']]
    if failed:
        _fail('One or more checks failed: ' + str(failed))
    return checks
