"use client";

import { useEffect, useRef, useState } from "react";
import { errorMessage } from "@/lib/api";
import {
  CAMPAIGN_CHANNELS,
  campaignChannelLabel,
  campaignsApi,
  mergeSelections,
  selectionSummary,
  toggleGuestChannel,
  type AudienceFilterParams,
  type AudienceGuest,
  type CampaignChannel,
  type CampaignEventChoice,
  type SelectionMap,
} from "@/lib/campaigns";
import { formatToman, persianDigits } from "@/lib/format";
import { guestsApi, type InterestTag } from "@/lib/guests";
import { Button } from "@/components/ui";
import styles from "./campaigns.module.css";

const PAGE_SIZE = 30;

const CHANNEL_DOT: Record<CampaignChannel, string> = {
  telegram: styles.dotTelegram,
  bale: styles.dotBale,
  sms: styles.dotSms,
};

const CHANNEL_FILTER_OPTIONS: Array<{
  value: AudienceFilterParams["channel_filter"];
  label: string;
}> = [
  { value: "all", label: "همه" },
  { value: "telegram", label: "تلگرام" },
  { value: "bale", label: "بله" },
  { value: "any_bot", label: "دارای ربات" },
  { value: "sms_only", label: "فقط پیامک" },
];

function ColumnCheck({
  channel,
  rows,
  selections,
  enabled,
  onTogglePage,
}: {
  channel: CampaignChannel;
  rows: AudienceGuest[];
  selections: SelectionMap;
  enabled: boolean;
  onTogglePage: (channel: CampaignChannel, checked: boolean) => void;
}) {
  const ref = useRef<HTMLInputElement>(null);
  const eligible = rows.filter((row) => row.channels[channel]);
  const checkedCount = eligible.filter((row) => selections[row.guest_id]?.includes(channel)).length;
  useEffect(() => {
    if (ref.current) ref.current.indeterminate = checkedCount > 0 && checkedCount < eligible.length;
  }, [checkedCount, eligible.length]);

  return (
    <label className={styles.colHeadCheck}>
      <input
        ref={ref}
        type="checkbox"
        className={styles.rowCheck}
        aria-label={`انتخاب همهٔ موارد فعال ${campaignChannelLabel[channel]} در این صفحه`}
        checked={eligible.length > 0 && checkedCount === eligible.length}
        disabled={!enabled || eligible.length === 0}
        onChange={(event) => onTogglePage(channel, event.target.checked)}
      />
      <span className={`${styles.dot} ${CHANNEL_DOT[channel]}`} aria-hidden="true" />
      <span>{campaignChannelLabel[channel]}</span>
    </label>
  );
}

export function CampaignAudienceTable({
  events,
  filters,
  onFiltersChange,
  selections,
  onSelectionsChange,
}: {
  events: CampaignEventChoice[];
  filters: AudienceFilterParams;
  onFiltersChange: (next: AudienceFilterParams) => void;
  selections: SelectionMap;
  onSelectionsChange: (next: SelectionMap) => void;
}) {
  const [tags, setTags] = useState<InterestTag[]>([]);
  const [genders, setGenders] = useState<string[]>([]);
  const [rows, setRows] = useState<AudienceGuest[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [enabledChannels, setEnabledChannels] = useState<Record<CampaignChannel, boolean>>({
    telegram: false, bale: false, sms: false,
  });
  const [loading, setLoading] = useState(true);
  const [bulkBusy, setBulkBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [selectedOnly, setSelectedOnly] = useState(false);

  useEffect(() => {
    let active = true;
    Promise.all([guestsApi.tags(), guestsApi.filterOptions()])
      .then(([tagList, opts]) => {
        if (!active) return;
        setTags(tagList);
        setGenders(opts.genders);
      })
      .catch(() => { /* optional filter lists */ });
    return () => { active = false; };
  }, []);

  const filterKey = JSON.stringify(filters);
  useEffect(() => { setOffset(0); }, [filterKey]);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    campaignsApi.audience(filters, PAGE_SIZE, offset)
      .then((res) => {
        if (!active) return;
        setRows(res.items);
        setTotal(res.total);
        setEnabledChannels(res.enabled_channels);
      })
      .catch((caught) => { if (active) setError(errorMessage(caught)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [filterKey, offset]);

  const visibleRows = selectedOnly
    ? rows.filter((row) => (selections[row.guest_id]?.length ?? 0) > 0)
    : rows;
  const summary = selectionSummary(selections);
  const hasActiveFilters = Boolean(
    filters.q.trim() ||
    filters.interest_tag_ids.length > 0 ||
    filters.attended_event_ids.length > 0 ||
    filters.attendance_history !== "all" ||
    filters.finance_filter !== "all" ||
    filters.channel_filter !== "all" ||
    filters.gender,
  );

  function resetFilters() {
    onFiltersChange({
      ...filters,
      q: "",
      interest_tag_ids: [],
      attended_event_ids: [],
      attendance_history: "all",
      finance_filter: "all",
      channel_filter: "all",
      gender: null,
    });
  }

  function toggleOne(guestId: number, channel: CampaignChannel, checked: boolean) {
    onSelectionsChange(toggleGuestChannel(selections, guestId, channel, checked));
    setNotice("");
  }

  function togglePageChannel(channel: CampaignChannel, checked: boolean) {
    let next = selections;
    for (const row of visibleRows) {
      if (!row.channels[channel]) continue;
      next = toggleGuestChannel(next, row.guest_id, channel, checked);
    }
    onSelectionsChange(next);
    setNotice("");
  }

  async function bulkSelect(mode: "smart" | "channel", channel?: CampaignChannel) {
    setBulkBusy(true);
    setError("");
    setNotice("");
    try {
      const res = await campaignsApi.selectAudience(filters, mode, channel);
      onSelectionsChange(mergeSelections(selections, res.items));
      const modeText = mode === "smart"
        ? "انتخاب هوشمند (اولویت ربات، وگرنه پیامک)"
        : `همهٔ موارد فعال ${campaignChannelLabel[channel!]}`;
      setNotice(
        `${modeText}: ${persianDigits(res.items.length)} مورد اضافه شد` +
        (res.truncated ? ` (تا سقف ${persianDigits(res.max_recipients)} مخاطب).` : "."),
      );
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBulkBusy(false);
    }
  }

  return (
    <section className={styles.sectionCard} aria-labelledby="campaign-step-2">
      <div className={styles.sectionHead}>
        <div>
          <span className={styles.kicker}>گام ۲ از ۳</span>
          <h3 id="campaign-step-2">انتخاب مخاطبان و بستر ارسال</h3>
          <p>
            هشتی‌نشین‌ها را فیلتر کنید و بستر ارسال هر فرد را مشخص کنید؛ بسترهایی که کاربر به ربات آن متصل نیست غیرفعال‌اند.
          </p>
        </div>
        <span className={styles.countBadge}>
          {persianDigits(total)} نفر مطابق فیلتر
        </span>
      </div>

      <div className={styles.filterPanel}>
        <div className={styles.filterTopRow}>
          <div className={styles.searchWrap}>
            <svg
              className={styles.searchIcon}
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.2"
              strokeLinecap="round"
              strokeLinejoin="round"
              aria-hidden="true"
            >
              <circle cx="11" cy="11" r="7" />
              <path d="m20 20-3.5-3.5" />
            </svg>
            <input
              id="camp-q"
              type="search"
              className={styles.searchInput}
              aria-label="جستجو بر اساس نام یا شماره موبایل"
              value={filters.q}
              placeholder="جستجو با نام، نام خانوادگی یا شماره موبایل…"
              onChange={(e) => onFiltersChange({ ...filters, q: e.target.value })}
            />
          </div>

          <div className={styles.segmented} role="tablist" aria-label="فیلتر بستر متصل">
            {CHANNEL_FILTER_OPTIONS.map((opt) => (
              <button
                key={opt.value}
                type="button"
                role="tab"
                aria-selected={filters.channel_filter === opt.value}
                className={`${styles.segBtn} ${filters.channel_filter === opt.value ? styles.segBtnActive : ""}`}
                onClick={() => onFiltersChange({ ...filters, channel_filter: opt.value })}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        <div className={styles.filterSelectsRow}>
          <div className={styles.fieldGroup}>
            <label htmlFor="camp-tag" className={styles.fieldLabel}>برچسب علاقه</label>
            <select
              id="camp-tag"
              className={`${styles.selectInput} ${filters.interest_tag_ids.length > 0 ? styles.selectInputActive : ""}`}
              value={filters.interest_tag_ids[0] ?? ""}
              onChange={(e) => onFiltersChange({
                ...filters,
                interest_tag_ids: e.target.value ? [Number(e.target.value)] : [],
              })}
            >
              <option value="">همهٔ برچسب‌ها</option>
              {tags.map((tag) => (
                <option key={tag.id} value={tag.id}>{tag.name}</option>
              ))}
            </select>
          </div>

          <div className={styles.fieldGroup}>
            <label htmlFor="camp-past-ev" className={styles.fieldLabel}>شرکت‌کنندگان هشتی قبلی</label>
            <select
              id="camp-past-ev"
              className={`${styles.selectInput} ${filters.attended_event_ids.length > 0 ? styles.selectInputActive : ""}`}
              value={filters.attended_event_ids[0] ?? ""}
              onChange={(e) => onFiltersChange({
                ...filters,
                attended_event_ids: e.target.value ? [Number(e.target.value)] : [],
              })}
            >
              <option value="">همهٔ هشتی‌ها</option>
              {events.map((ev) => (
                <option key={ev.id} value={ev.id}>
                  هشتی {persianDigits(ev.event_number)} — {ev.title}
                </option>
              ))}
            </select>
          </div>

          <div className={styles.fieldGroup}>
            <label htmlFor="camp-att" className={styles.fieldLabel}>سابقهٔ حضور</label>
            <select
              id="camp-att"
              className={`${styles.selectInput} ${filters.attendance_history !== "all" ? styles.selectInputActive : ""}`}
              value={filters.attendance_history}
              onChange={(e) => onFiltersChange({
                ...filters,
                attendance_history: e.target.value as AudienceFilterParams["attendance_history"],
              })}
            >
              <option value="all">همه</option>
              <option value="any">حداقل یک حضور</option>
              <option value="none">بدون حضور قبلی</option>
            </select>
          </div>

          <div className={styles.fieldGroup}>
            <label htmlFor="camp-fin" className={styles.fieldLabel}>وضعیت مالی</label>
            <select
              id="camp-fin"
              className={`${styles.selectInput} ${filters.finance_filter !== "all" ? styles.selectInputActive : ""}`}
              value={filters.finance_filter}
              onChange={(e) => onFiltersChange({
                ...filters,
                finance_filter: e.target.value as AudienceFilterParams["finance_filter"],
              })}
            >
              <option value="all">همه</option>
              <option value="debtor">بدهکار</option>
              <option value="has_credit">دارای موجودی کیف پول</option>
            </select>
          </div>

          {genders.length > 0 && (
            <div className={styles.fieldGroup}>
              <label htmlFor="camp-gender" className={styles.fieldLabel}>جنسیت</label>
              <select
                id="camp-gender"
                className={`${styles.selectInput} ${filters.gender ? styles.selectInputActive : ""}`}
                value={filters.gender ?? ""}
                onChange={(e) => onFiltersChange({ ...filters, gender: e.target.value || null })}
              >
                <option value="">همه</option>
                {genders.map((g) => <option key={g} value={g}>{g}</option>)}
              </select>
            </div>
          )}
        </div>

        {(filters.target_event_id !== null || hasActiveFilters) && (
          <div className={styles.filterFooterRow}>
            {filters.target_event_id !== null ? (
              <label className={styles.toggleCard}>
                <input
                  type="checkbox"
                  checked={filters.exclude_registered}
                  onChange={(e) => onFiltersChange({ ...filters, exclude_registered: e.target.checked })}
                />
                <span>پنهان‌کردن ثبت‌نام‌شده‌های فعلی این هشتی</span>
              </label>
            ) : <span />}

            {hasActiveFilters && (
              <button type="button" className={styles.resetFilterBtn} onClick={resetFilters}>
                پاک‌کردن فیلترها
              </button>
            )}
          </div>
        )}
      </div>

      <div className={styles.bulkToolbar}>
        <div className={styles.bulkLeft}>
          <button
            type="button"
            className={styles.smartPickBtn}
            disabled={bulkBusy || total === 0}
            onClick={() => bulkSelect("smart")}
          >
            <span aria-hidden="true">✨</span>
            <span>انتخاب هوشمند (ربات، وگرنه پیامک)</span>
          </button>

          <div className={styles.bulkChannelGroup}>
            <span className={styles.bulkChannelLabel}>انتخاب همه در فیلتر فعلی:</span>
            {CAMPAIGN_CHANNELS.map((ch) => (
              <button
                key={ch}
                type="button"
                className={styles.channelPickBtn}
                disabled={bulkBusy || total === 0 || !enabledChannels[ch]}
                onClick={() => bulkSelect("channel", ch)}
              >
                <span className={`${styles.dot} ${CHANNEL_DOT[ch]}`} aria-hidden="true" />
                <span>{campaignChannelLabel[ch]}</span>
              </button>
            ))}
          </div>
        </div>

        {summary.deliveries > 0 && (
          <button
            type="button"
            className={styles.clearSelBtn}
            onClick={() => { onSelectionsChange({}); setNotice(""); }}
          >
            پاک‌کردن انتخاب‌ها ({persianDigits(summary.deliveries)})
          </button>
        )}
      </div>

      {error && <p className="alert error" role="alert">{error}</p>}
      {notice && <p className="alert success" role="status">{notice}</p>}

      <div className={styles.tableWrap}>
        <table className={styles.matrixTable}>
          <thead>
            <tr>
              <th>هشتی‌نشین</th>
              {CAMPAIGN_CHANNELS.map((ch) => (
                <th key={ch} className={styles.chCol}>
                  <ColumnCheck
                    channel={ch}
                    rows={visibleRows}
                    selections={selections}
                    enabled={enabledChannels[ch]}
                    onTogglePage={togglePageChannel}
                  />
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr>
                <td colSpan={4} style={{ textAlign: "center", padding: "1.5rem" }}>
                  در حال دریافت فهرست هشتی‌نشین‌ها…
                </td>
              </tr>
            ) : visibleRows.length === 0 ? (
              <tr>
                <td colSpan={4} style={{ textAlign: "center", padding: "1.5rem", color: "#587184" }}>
                  مخاطبی با این فیلتر پیدا نشد.
                </td>
              </tr>
            ) : (
              visibleRows.map((row) => {
                const selectedForGuest = selections[row.guest_id] ?? [];
                const isSelected = selectedForGuest.length > 0;
                const initial = (row.first_name || row.full_name || "ه").trim().charAt(0);
                return (
                  <tr key={row.guest_id} className={isSelected ? styles.rowSelected : ""}>
                    <td>
                      <div className={styles.guestCell}>
                        <span className={styles.guestAvatar} aria-hidden="true">{initial}</span>
                        <div className={styles.guestInfo}>
                          <strong>{row.full_name}</strong>
                          <div className={styles.guestMeta}>
                            <span dir="ltr">{persianDigits(row.phone)}</span>
                            <span>·</span>
                            <span>{persianDigits(row.attended_count)} حضور</span>
                            {row.total_debt > 0 && (
                              <span className={`${styles.pill} ${styles.pillWarn}`}>
                                بدهی: {formatToman(row.total_debt)}
                              </span>
                            )}
                            {row.already_registered && (
                              <span className={`${styles.pill} ${styles.pillOk}`}>ثبت‌نام‌شده</span>
                            )}
                            {row.tags.slice(0, 3).map((tag) => (
                              <span key={tag.id} className={styles.pill}>{tag.name}</span>
                            ))}
                          </div>
                        </div>
                      </div>
                    </td>
                    {CAMPAIGN_CHANNELS.map((ch) => {
                      const available = row.channels[ch];
                      const checked = Boolean(selectedForGuest.includes(ch));
                      return (
                        <td
                          key={ch}
                          className={`${styles.chCol} ${available && checked ? styles.chCellChecked : ""}`}
                        >
                          <label
                            className={`${styles.chCellLabel} ${!available ? styles.chCellDisabled : ""}`}
                            title={available ? campaignChannelLabel[ch] : `${campaignChannelLabel[ch]} برای این فرد در دسترس نیست`}
                          >
                            <input
                              type="checkbox"
                              className={styles.rowCheck}
                              disabled={!available}
                              checked={available && checked}
                              aria-label={`${campaignChannelLabel[ch]} برای ${row.full_name}`}
                              onChange={(e) => toggleOne(row.guest_id, ch, e.target.checked)}
                            />
                          </label>
                        </td>
                      );
                    })}
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      <div className={styles.pager}>
        <span>
          نمایش {persianDigits(total === 0 ? 0 : offset + 1)} تا{" "}
          {persianDigits(Math.min(offset + PAGE_SIZE, total))} از {persianDigits(total)} نفر
        </span>
        <div className={styles.actionsRow}>
          <label className={styles.toggleCard} style={{ padding: ".35rem .7rem", fontSize: ".78rem" }}>
            <input
              type="checkbox"
              checked={selectedOnly}
              onChange={(e) => setSelectedOnly(e.target.checked)}
            />
            <span>فقط انتخاب‌شده‌های این صفحه</span>
          </label>
          <Button
            type="button"
            className="secondary"
            disabled={offset === 0}
            onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
          >
            قبلی
          </Button>
          <Button
            type="button"
            className="secondary"
            disabled={offset + PAGE_SIZE >= total}
            onClick={() => setOffset(offset + PAGE_SIZE)}
          >
            بعدی
          </Button>
        </div>
      </div>
    </section>
  );
}
