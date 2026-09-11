"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, CalendarClock, CarFront, CircleDollarSign, Landmark, LoaderCircle, MapPin, MessageSquareText, Palette } from "lucide-react";
import SmsConsentCheckbox from "@/components/SmsConsentCheckbox";
import { getApiUrl } from "@/lib/api";
import { SMS_OPT_IN_TEXT_VERSION } from "@/lib/sms-consent";
import type {
  PublicQuoteAuditResponse,
  VehicleCatalogOptionsResponse,
  VehiclePricingGuidanceResponse,
} from "@/lib/types";
import { US_STATE_OPTIONS } from "@/lib/us-states";
import { CURATED_VEHICLE_MAKES, sanitizeVehicleMakeOptions } from "@/lib/vehicle-catalog";

const DRIVETRAIN_OPTIONS = [
  { value: "", label: "Any / let the agent filter" },
  { value: "4WD", label: "4WD" },
  { value: "AWD", label: "AWD" },
  { value: "FWD", label: "FWD" },
  { value: "RWD", label: "RWD" },
];

const REQUEST_DRAFT_STORAGE_KEY = "otdzen:new-request-draft";

const FINANCE_MODE_OPTIONS = [
  {
    value: "cash",
    label: "Cash / outside draft",
    description: "Use when the shopper is not asking the dealer to arrange financing.",
    icon: CircleDollarSign,
  },
  {
    value: "finance",
    label: "Dealer financing",
    description: "Use when dealer finance terms, rate markups, and lender incentives need review.",
    icon: Landmark,
  },
  {
    value: "lease",
    label: "Lease",
    description: "Use when monthly payment, due-at-signing, money factor, and residual need review.",
    icon: CalendarClock,
  },
  {
    value: "undecided",
    label: "Undecided",
    description: "Use when you want OTDZEN to keep cash, finance, and lease language noncommittal.",
    icon: MessageSquareText,
  },
];

type RequestFormErrors = Partial<
  Record<
    | "form"
    | "purchase_state"
    | "search_city"
    | "finance_mode"
    | "year_range"
    | "make"
    | "model"
    | "trim"
    | "msrp_cap"
    | "target_otd"
    | "walk_away_otd"
    | "buyer_sms_phone",
    string
  >
>;

async function fetchCatalogOptions<T>(path: string): Promise<T> {
  const response = await fetch(getApiUrl(path), {
    method: "GET",
    cache: "no-store",
  });

  if (!response.ok) {
    throw new Error(`Catalog request failed with status ${response.status}`);
  }

  return (await response.json()) as T;
}

export default function NewRequestPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const publicAuditSessionId = searchParams.get("public_audit") ?? searchParams.get("public_audit_session_id");
  const [loading, setLoading] = useState(false);
  const [buyerSessionStatus, setBuyerSessionStatus] = useState<"checking" | "present" | "missing">("checking");
  const [catalogError, setCatalogError] = useState<string | null>(null);
  const [catalogBootstrapping, setCatalogBootstrapping] = useState(true);
  const [modelsLoading, setModelsLoading] = useState(false);
  const [trimsLoading, setTrimsLoading] = useState(false);
  const [colorsLoading, setColorsLoading] = useState(false);
  const [pricingLoading, setPricingLoading] = useState(false);
  const [pricingQueued, setPricingQueued] = useState(false);
  const [modelReloadNonce, setModelReloadNonce] = useState(0);
  const [trimReloadNonce, setTrimReloadNonce] = useState(0);
  const [colorReloadNonce, setColorReloadNonce] = useState(0);
  const [yearOptions, setYearOptions] = useState<string[]>([]);
  const [makeOptions, setMakeOptions] = useState<string[]>([]);
  const [modelOptions, setModelOptions] = useState<string[]>([]);
  const [modelSource, setModelSource] = useState("manual_only");
  const [modelEntryMode, setModelEntryMode] = useState<"suggested" | "custom">("suggested");
  const [trimOptions, setTrimOptions] = useState<string[]>([]);
  const [trimSource, setTrimSource] = useState("manual_only");
  const [trimEntryMode, setTrimEntryMode] = useState<"suggested" | "custom">("suggested");
  const [colorOptions, setColorOptions] = useState<string[]>([]);
  const [colorSource, setColorSource] = useState("manual_only");
  const [pricingGuidance, setPricingGuidance] = useState<VehiclePricingGuidanceResponse | null>(null);
  const [pricingError, setPricingError] = useState<string | null>(null);
  const [publicAudit, setPublicAudit] = useState<PublicQuoteAuditResponse | null>(null);
  const [publicAuditError, setPublicAuditError] = useState<string | null>(null);
  const [publicAuditLoading, setPublicAuditLoading] = useState(false);
  const [formErrors, setFormErrors] = useState<RequestFormErrors>({});
  const publicAuditAppliedRef = useRef<string | null>(null);
  const manualOverrideKeysRef = useRef({
    trimSelectionKey: "",
    msrpSelectionKey: "",
    targetSelectionKey: "",
  });
  const pricingGuidanceRef = useRef<VehiclePricingGuidanceResponse | null>(null);

  const [formData, setFormData] = useState({
    purchase_state: "",
    search_city: "",
    year_range: "",
    make: "",
    model: "",
    trim: "",
    drivetrain: "",
    color_preferences: "",
    option_constraints: "",
    msrp_cap: "",
    target_otd: "",
    walk_away_otd: "",
    finance_mode: "",
    radius_miles: "100",
    buyer_sms_phone: "",
    sms_opt_in: false,
    notes: "",
  });
  const [draftRestored, setDraftRestored] = useState(false);
  const draftRestoredRef = useRef(false);

  // Draft autosave: restore once on mount, persist on every change, clear on
  // successful submit.
  useEffect(() => {
    if (draftRestoredRef.current) return;
    draftRestoredRef.current = true;
    try {
      const raw = window.localStorage.getItem(REQUEST_DRAFT_STORAGE_KEY);
      if (!raw) return;
      const draft = JSON.parse(raw) as typeof formData | null;
      if (!draft || typeof draft !== "object") return;
      setFormData((prev) => ({ ...prev, ...draft }));
      setDraftRestored(true);
    } catch {
      // A malformed draft is ignored; the form starts empty.
    }
  }, []);

  useEffect(() => {
    if (!draftRestoredRef.current) return;
    const handle = window.setTimeout(() => {
      try {
        window.localStorage.setItem(REQUEST_DRAFT_STORAGE_KEY, JSON.stringify(formData));
      } catch {
        // Storage full/blocked — drafting is best-effort.
      }
    }, 400);
    return () => window.clearTimeout(handle);
  }, [formData]);
  const trimSelectionKey = buildTrimSelectionKey(formData.year_range, formData.make, formData.model);
  const pricingSelectionKey = buildPricingSelectionKey(
    formData.purchase_state,
    formData.year_range,
    formData.make,
    formData.model,
    formData.trim,
    formData.finance_mode,
    formData.radius_miles,
  );
  const pricingResearchActive = pricingQueued || pricingLoading;
  const pricingCardLoading = pricingResearchActive && !pricingGuidance;
  const pricingRefreshing = pricingResearchActive && Boolean(pricingGuidance);
  const modelMatchesSuggestion = modelOptions.includes(formData.model);
  const showCustomModelInput = modelEntryMode === "custom" || Boolean(formData.model && !modelMatchesSuggestion);
  const modelPickerValue = modelMatchesSuggestion ? formData.model : showCustomModelInput ? "__custom__" : "";
  const trimMatchesSuggestion = trimOptions.includes(formData.trim);
  const showCustomTrimInput = trimOptions.length === 0 || trimEntryMode === "custom" || Boolean(formData.trim && !trimMatchesSuggestion);
  const trimPickerValue = trimMatchesSuggestion ? formData.trim : showCustomTrimInput ? "__custom__" : "";
  const selectedColorPreferences = parseConstraintInput(formData.color_preferences);
  const clearFormError = (name: keyof RequestFormErrors) => {
    setFormErrors((current) => {
      if (!current[name] && !current.form) {
        return current;
      }
      const next = { ...current };
      delete next[name];
      delete next.form;
      return next;
    });
  };

  useEffect(() => {
    pricingGuidanceRef.current = pricingGuidance;
  }, [pricingGuidance]);

  useEffect(() => {
    let cancelled = false;

    if (!publicAuditSessionId) {
      setPublicAudit(null);
      setPublicAuditError(null);
      publicAuditAppliedRef.current = null;
      return () => {
        cancelled = true;
      };
    }

    const loadPublicAudit = async () => {
      setPublicAuditLoading(true);
      setPublicAuditError(null);
      try {
        const response = await fetch(getApiUrl(`/api/public/quote-audit/${encodeURIComponent(publicAuditSessionId)}`), {
          method: "GET",
          cache: "no-store",
        });
        if (!response.ok) {
          const payload = (await response.json().catch(() => null)) as { detail?: string } | null;
          throw new Error(payload?.detail ?? "Imported audit could not be loaded.");
        }
        const payload = (await response.json()) as PublicQuoteAuditResponse;
        if (!cancelled) {
          setPublicAudit(payload);
        }
      } catch (error) {
        console.error(error);
        if (!cancelled) {
          setPublicAudit(null);
          setPublicAuditError(error instanceof Error ? error.message : "Imported audit could not be loaded.");
        }
      } finally {
        if (!cancelled) {
          setPublicAuditLoading(false);
        }
      }
    };

    void loadPublicAudit();
    return () => {
      cancelled = true;
    };
  }, [publicAuditSessionId]);

  useEffect(() => {
    if (!publicAudit || !publicAuditSessionId) {
      return;
    }
    if (publicAuditAppliedRef.current === publicAuditSessionId) {
      return;
    }

    publicAuditAppliedRef.current = publicAuditSessionId;
    const seed = publicAudit.workspace_seed;
    const importNote = buildPublicAuditImportNote(publicAudit);
    const importedTargetOtd = publicAudit.clean_otd ?? publicAudit.quoted_otd;

    setFormData((prev) => {
      const noteSections: string[] = [];
      if (seed?.notes && !prev.notes.includes(seed.notes)) {
        noteSections.push(seed.notes);
      }
      if (importNote && !prev.notes.includes(importNote) && importNote !== seed?.notes) {
        noteSections.push(importNote);
      }
      if (prev.notes) {
        noteSections.push(prev.notes);
      }

      return {
        ...prev,
        year_range: seed?.year_range || prev.year_range,
        make: seed?.make || prev.make,
        model: seed?.model || prev.model,
        trim: seed?.trim || prev.trim,
        target_otd:
          prev.target_otd || importedTargetOtd === null
            ? prev.target_otd
            : toSuggestedInputValue(importedTargetOtd),
        notes: noteSections.join("\n\n") || prev.notes,
      };
    });
  }, [publicAudit, publicAuditSessionId]);

  useEffect(() => {
    let cancelled = false;

    if (buyerSessionStatus === "checking") {
      return () => {
        cancelled = true;
      };
    }

    if (buyerSessionStatus === "missing") {
      setCatalogBootstrapping(false);
      setCatalogError(null);
      setMakeOptions([...CURATED_VEHICLE_MAKES]);
      return () => {
        cancelled = true;
      };
    }

    const loadCatalog = async () => {
      setCatalogBootstrapping(true);
      try {
        const [yearsResponse, makesResponse] = await Promise.all([
          fetchCatalogOptions<VehicleCatalogOptionsResponse>("/api/vehicle-catalog/years"),
          fetchCatalogOptions<VehicleCatalogOptionsResponse>("/api/vehicle-catalog/makes"),
        ]);
        if (cancelled) {
          return;
        }

        setYearOptions(yearsResponse.options);
        setMakeOptions(sanitizeVehicleMakeOptions(makesResponse.options));
        setCatalogError(null);
        setFormData((prev) => {
          if (prev.year_range) {
            return prev;
          }
          const currentYear = `${new Date().getFullYear()}`;
          return {
            ...prev,
            year_range: yearsResponse.options.includes(currentYear)
              ? currentYear
              : (yearsResponse.options[0] ?? ""),
          };
        });
      } catch (error) {
        console.error(error);
        if (!cancelled) {
          setMakeOptions([...CURATED_VEHICLE_MAKES]);
          setCatalogError("The live catalog is temporarily unavailable. You can still enter vehicle details manually.");
        }
      } finally {
        if (!cancelled) {
          setCatalogBootstrapping(false);
        }
      }
    };

    void loadCatalog();
    return () => {
      cancelled = true;
    };
  }, [buyerSessionStatus]);

  useEffect(() => {
    let cancelled = false;

    const loadBuyerSession = async () => {
      try {
        const response = await fetch("/api/buyer-session", {
          method: "GET",
          cache: "no-store",
        });
        if (!response.ok) {
          if (!cancelled) {
            setBuyerSessionStatus("missing");
          }
          return;
        }

        const payload = (await response.json()) as {
          buyer?: {
            homeState?: string | null;
          } | null;
        };
        const homeState = payload.buyer?.homeState?.trim().toUpperCase() ?? "";
        if (!cancelled) {
          setBuyerSessionStatus(payload.buyer ? "present" : "missing");
          if (homeState) {
            setFormData((prev) => (prev.purchase_state ? prev : { ...prev, purchase_state: homeState }));
          }
        }
      } catch (error) {
        console.error(error);
        if (!cancelled) {
          setBuyerSessionStatus("missing");
        }
      }
    };

    void loadBuyerSession();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;

    if (buyerSessionStatus !== "present" || !formData.year_range || !formData.make) {
      setModelOptions([]);
      setModelSource("manual_only");
      setModelEntryMode("suggested");
      setModelsLoading(false);
      return () => {
        cancelled = true;
      };
    }

    const loadModels = async () => {
      setModelsLoading(true);
      setModelOptions([]);
      try {
        const response = await fetchCatalogOptions<VehicleCatalogOptionsResponse>(
          `/api/vehicle-catalog/models?make=${encodeURIComponent(formData.make)}&year=${encodeURIComponent(formData.year_range)}`,
        );
        if (!cancelled) {
          setModelOptions(response.options);
          setModelSource(response.source);
          if (response.options.length > 0) {
            setModelEntryMode("suggested");
          }
        }
      } catch (error) {
        console.error(error);
        if (!cancelled) {
          setModelOptions([]);
          setModelSource("manual_only");
        }
      } finally {
        if (!cancelled) {
          setModelsLoading(false);
        }
      }
    };

    void loadModels();
    return () => {
      cancelled = true;
    };
  }, [buyerSessionStatus, formData.make, formData.year_range, modelReloadNonce]);

  useEffect(() => {
    let cancelled = false;

    if (buyerSessionStatus !== "present" || !formData.year_range || !formData.make || !formData.model) {
      setTrimOptions([]);
      setTrimSource("manual_only");
      setTrimEntryMode("suggested");
      setTrimsLoading(false);
      return () => {
        cancelled = true;
      };
    }

    const loadTrims = async () => {
      const currentTrimSelectionKey = buildTrimSelectionKey(formData.year_range, formData.make, formData.model);
      setTrimsLoading(true);
      setTrimOptions([]);
      try {
        const response = await fetchCatalogOptions<VehicleCatalogOptionsResponse>(
          `/api/vehicle-catalog/trims?make=${encodeURIComponent(formData.make)}&model=${encodeURIComponent(formData.model)}&year=${encodeURIComponent(formData.year_range)}`,
        );
        if (!cancelled) {
          setTrimOptions(response.options);
          setTrimSource(response.source);
          setTrimEntryMode("suggested");
          if (response.options.length === 1) {
            setFormData((prev) => {
              if (prev.trim || manualOverrideKeysRef.current.trimSelectionKey === currentTrimSelectionKey) {
                return prev;
              }
              return { ...prev, trim: response.options[0] };
            });
          }
        }
      } catch (error) {
        console.error(error);
        if (!cancelled) {
          setTrimOptions([]);
          setTrimSource("manual_only");
        }
      } finally {
        if (!cancelled) {
          setTrimsLoading(false);
        }
      }
    };

    void loadTrims();
    return () => {
      cancelled = true;
    };
  }, [buyerSessionStatus, formData.make, formData.model, formData.year_range, trimReloadNonce]);

  useEffect(() => {
    let cancelled = false;

    if (buyerSessionStatus !== "present" || !formData.year_range || !formData.make || !formData.model) {
      setColorOptions([]);
      setColorSource("manual_only");
      setColorsLoading(false);
      return () => {
        cancelled = true;
      };
    }

    const loadColors = async () => {
      setColorsLoading(true);
      setColorOptions([]);
      try {
        const response = await fetchCatalogOptions<VehicleCatalogOptionsResponse>(
          `/api/vehicle-catalog/colors?make=${encodeURIComponent(formData.make)}&model=${encodeURIComponent(formData.model)}&year=${encodeURIComponent(formData.year_range)}`,
        );
        if (!cancelled) {
          setColorOptions(response.options);
          setColorSource(response.source);
        }
      } catch (error) {
        console.error(error);
        if (!cancelled) {
          setColorOptions([]);
          setColorSource("manual_only");
        }
      } finally {
        if (!cancelled) {
          setColorsLoading(false);
        }
      }
    };

    void loadColors();
    return () => {
      cancelled = true;
    };
  }, [buyerSessionStatus, formData.make, formData.model, formData.year_range, colorReloadNonce]);

  useEffect(() => {
    let cancelled = false;

    if (
      buyerSessionStatus !== "present" ||
      !formData.purchase_state ||
      !formData.year_range ||
      !formData.make ||
      !formData.model
    ) {
      setPricingGuidance(null);
      setPricingError(null);
      setPricingLoading(false);
      setPricingQueued(false);
      return () => {
        cancelled = true;
      };
    }

    const currentPricingSelectionKey = buildPricingSelectionKey(
      formData.purchase_state,
      formData.year_range,
      formData.make,
      formData.model,
      formData.trim,
      formData.finance_mode,
      formData.radius_miles,
    );
    setPricingError(null);
    setPricingQueued(true);

    const timeoutHandle = window.setTimeout(() => {
      const loadPricingGuidance = async () => {
        setPricingLoading(true);

        try {
          const searchParams = new URLSearchParams({
            purchase_state: formData.purchase_state,
            make: formData.make,
            model: formData.model,
            trim: formData.trim || "Base",
            year: formData.year_range,
            radius_miles: formData.radius_miles,
            finance_mode: formData.finance_mode || "cash",
          });
          const guidance = await fetchCatalogOptions<VehiclePricingGuidanceResponse>(
            `/api/vehicle-catalog/pricing-guidance?${searchParams.toString()}`,
          );

          if (!cancelled) {
            setPricingGuidance(guidance);
            setPricingError(null);
            setFormData((prev) => {
              let changed = false;
              const next = { ...prev };

              if (
                guidance.suggested_msrp_cap !== null &&
                manualOverrideKeysRef.current.msrpSelectionKey !== currentPricingSelectionKey
              ) {
                next.msrp_cap = toSuggestedInputValue(guidance.suggested_msrp_cap);
                changed = true;
              }

              if (
                guidance.suggested_target_otd !== null &&
                manualOverrideKeysRef.current.targetSelectionKey !== currentPricingSelectionKey
              ) {
                next.target_otd = toSuggestedInputValue(guidance.suggested_target_otd);
                changed = true;
              }

              return changed ? next : prev;
            });
          }
        } catch (error) {
          console.error(error);
          if (!cancelled) {
            setPricingError(
              pricingGuidanceRef.current
                ? "The latest pricing refresh failed. Previous guidance is still shown while you decide whether to keep it or enter your own numbers."
                : "Current pricing guidance is temporarily unavailable. You can still enter your own numbers.",
            );
          }
        } finally {
          if (!cancelled) {
            setPricingLoading(false);
            setPricingQueued(false);
          }
        }
      };

      void loadPricingGuidance();
    }, 500);

    return () => {
      cancelled = true;
      window.clearTimeout(timeoutHandle);
    };
  }, [
    buyerSessionStatus,
    formData.purchase_state,
    formData.year_range,
    formData.make,
    formData.model,
    formData.trim,
    formData.finance_mode,
    formData.radius_miles,
  ]);

  const handleChange = (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => {
    const { name, value } = event.target;
    clearFormError(name as keyof RequestFormErrors);
    if (name === "target_otd") {
      clearFormError("walk_away_otd");
    }
    setFormData((prev) => {
      if (name === "make") {
        setModelEntryMode("suggested");
        setTrimEntryMode("suggested");
        return { ...prev, make: value, model: "", trim: "", color_preferences: "", msrp_cap: "", target_otd: "", walk_away_otd: "" };
      }
      if (name === "model") {
        setModelEntryMode(modelOptions.includes(value) ? "suggested" : "custom");
        setTrimEntryMode("suggested");
        return { ...prev, model: value, trim: "", color_preferences: "", msrp_cap: "", target_otd: "", walk_away_otd: "" };
      }
      if (name === "year_range") {
        setModelEntryMode("suggested");
        setTrimEntryMode("suggested");
        return { ...prev, year_range: value, model: "", trim: "", color_preferences: "", msrp_cap: "", target_otd: "", walk_away_otd: "" };
      }
      if (name === "trim") {
        manualOverrideKeysRef.current.trimSelectionKey = trimSelectionKey;
        setTrimEntryMode(trimOptions.includes(value) ? "suggested" : "custom");
        return { ...prev, trim: value, msrp_cap: "", target_otd: "", walk_away_otd: "" };
      }
      if (name === "msrp_cap") {
        manualOverrideKeysRef.current.msrpSelectionKey = pricingSelectionKey;
      }
      if (name === "target_otd") {
        manualOverrideKeysRef.current.targetSelectionKey = pricingSelectionKey;
      }
      return { ...prev, [name]: value };
    });
  };

  const toggleColorPreference = (color: string) => {
    setFormData((prev) => {
      const current = parseConstraintInput(prev.color_preferences);
      const exists = current.some((entry) => entry.toLocaleLowerCase() === color.toLocaleLowerCase());
      const nextColors = exists ? current.filter((entry) => entry.toLocaleLowerCase() !== color.toLocaleLowerCase()) : [...current, color];
      return { ...prev, color_preferences: nextColors.join(", ") };
    });
  };

  const clearColorPreferences = () => {
    setFormData((prev) => ({ ...prev, color_preferences: "" }));
  };

  const handleSmsOptInChange = (event: React.ChangeEvent<HTMLInputElement>) => {
    const checked = event.target.checked;
    clearFormError("buyer_sms_phone");
    setFormData((prev) => ({ ...prev, sms_opt_in: checked }));
  };

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    const nextErrors: RequestFormErrors = {};

    if (buyerSessionStatus !== "present") {
      nextErrors.form = "Buyer sign-in is required before starting a request.";
    }
    if (!formData.year_range) {
      nextErrors.year_range = "Select or enter the vehicle year.";
    }
    if (!formData.make) {
      nextErrors.make = "Select or enter the vehicle make.";
    }
    if (!formData.model) {
      nextErrors.model = "Select or enter the vehicle model.";
    }
    if (formData.sms_opt_in && !formData.buyer_sms_phone.trim()) {
      nextErrors.buyer_sms_phone = "Enter a mobile phone number before opting in to text updates.";
    }
    if (
      formData.walk_away_otd &&
      formData.target_otd &&
      Number.parseFloat(formData.walk_away_otd) < Number.parseFloat(formData.target_otd)
    ) {
      nextErrors.walk_away_otd = "Walk-away OTD must be at least your target clean OTD.";
    }

    setFormErrors(nextErrors);
    if (Object.keys(nextErrors).length > 0) {
      return;
    }
    setLoading(true);

    try {
      const smsOptInSourcePath = `${window.location.pathname}${window.location.search}`;
      const payload = {
        public_audit_session_id: publicAuditSessionId || null,
        purchase_state: formData.purchase_state || null,
        search_city: formData.search_city || null,
        year_range: formData.year_range,
        make: formData.make,
        model: formData.model,
        trim: formData.trim || null,
        drivetrain: formData.drivetrain || null,
        color_preferences: parseConstraintInput(formData.color_preferences),
        option_constraints: parseConstraintInput(formData.option_constraints),
        msrp_cap: formData.msrp_cap ? Number.parseFloat(formData.msrp_cap) : null,
        target_otd: formData.target_otd ? Number.parseFloat(formData.target_otd) : null,
        walk_away_otd: formData.walk_away_otd ? Number.parseFloat(formData.walk_away_otd) : null,
        finance_mode: formData.finance_mode || null,
        radius_miles: Number.parseInt(formData.radius_miles, 10) || null,
        buyer_sms_phone: formData.buyer_sms_phone.trim() || null,
        sms_opt_in: formData.sms_opt_in,
        sms_opt_in_text_version: SMS_OPT_IN_TEXT_VERSION,
        sms_opt_in_source_path: smsOptInSourcePath,
        notes: formData.notes || null,
      };

      const response = await fetch(getApiUrl("/api/vehicle-requests"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      if (!response.ok) {
        let detail = "Failed to create request";
        try {
          const payload = (await response.json()) as { detail?: string };
          if (payload.detail) {
            detail = payload.detail;
          }
        } catch {
          // Ignore JSON parsing failures and keep the generic message.
        }
        throw new Error(detail);
      }

      try {
        window.localStorage.removeItem(REQUEST_DRAFT_STORAGE_KEY);
      } catch {
        // Best-effort cleanup; the draft is harmless if it lingers.
      }

      const responsePayload = (await response.json().catch(() => null)) as { id?: number } | null;
      if (typeof responsePayload?.id === "number") {
        router.push(`/app/requests/${responsePayload.id}`);
      } else {
        router.push("/app");
      }
      router.refresh();
    } catch (error) {
      console.error(error);
      setFormErrors({
        form: error instanceof Error ? error.message : "Error creating request. Please try again.",
      });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="mx-auto max-w-4xl py-8">
      <Link href="/app" className="mb-8 inline-flex items-center text-sm font-medium text-[var(--brand-slate)] transition hover:text-[var(--brand-navy)]">
        <ArrowLeft className="mr-2 h-4 w-4" />
        Back to overview
      </Link>

      <div className="mb-8">
        <p className="mb-2 text-xs font-semibold uppercase tracking-[0.26em] text-[var(--brand-teal)]">
          New request
        </p>
        <h1 className="mb-2 flex items-center gap-3 text-3xl font-semibold tracking-tight text-[var(--brand-navy)]">
          <CarFront className="h-8 w-8 text-[var(--brand-teal)]" />
          Create Vehicle Request
        </h1>
        <p className="max-w-3xl text-lg leading-8 text-[var(--brand-slate)]">
          All we need is the year, make, and model — OTDZEN researches current
          sticker and clean-OTD guidance for the rest. You can adjust any
          suggested number before submitting, and your draft is saved
          automatically as you type.
        </p>
      </div>

      <div className="rounded-[2rem] border border-[var(--border-soft)] bg-white p-8 shadow-[0_24px_60px_rgba(15,23,42,0.08)]">
        {draftRestored ? (
          <div className="mb-6 flex items-center justify-between gap-4 rounded-[1.5rem] border border-[rgba(18,181,203,0.18)] bg-[rgba(18,181,203,0.08)] p-4 text-sm text-[var(--brand-slate)]">
            <p>
              <span className="font-semibold text-[var(--brand-navy)]">Draft restored.</span>{" "}
              Your previous entries were saved automatically.
            </p>
            <button
              type="button"
              className="text-sm font-semibold text-[var(--brand-navy)] underline"
              onClick={() => {
                try {
                  window.localStorage.removeItem(REQUEST_DRAFT_STORAGE_KEY);
                } catch {
                  // Best-effort cleanup.
                }
                setDraftRestored(false);
                setFormData({
                  purchase_state: "",
                  search_city: "",
                  year_range: "",
                  make: "",
                  model: "",
                  trim: "",
                  drivetrain: "",
                  color_preferences: "",
                  option_constraints: "",
                  msrp_cap: "",
                  target_otd: "",
                  walk_away_otd: "",
                  finance_mode: "",
                  radius_miles: "100",
                  buyer_sms_phone: "",
                  sms_opt_in: false,
                  notes: "",
                });
              }}
            >
              Discard draft
            </button>
          </div>
        ) : null}

        {publicAuditLoading ? (
          <div className="mb-6 rounded-[1.5rem] border border-[var(--border-soft)] bg-[var(--surface-muted)] p-4 text-sm text-[var(--brand-slate)]">
            Loading imported quote audit...
          </div>
        ) : null}

        {publicAuditError ? (
          <div className="mb-6 rounded-[1.5rem] border border-[rgba(220,38,38,0.16)] bg-[rgba(239,68,68,0.08)] p-4 text-sm text-[var(--red-deep)]">
            {publicAuditError}
          </div>
        ) : null}

        {publicAudit ? (
          <div className="mb-6 rounded-[1.5rem] border border-[rgba(18,181,203,0.18)] bg-[rgba(18,181,203,0.08)] p-4 text-sm text-[var(--brand-slate)]">
            <p className="font-semibold text-[var(--brand-navy)]">Imported public audit</p>
            <p className="mt-2 leading-7">
              {publicAudit.vehicle_hint ?? "Dealer quote"} • {publicAudit.dealer_name ?? "Dealer name unresolved"}
            </p>
            <div className="mt-3 grid gap-3 sm:grid-cols-3">
              <div className="rounded-[1rem] bg-white/70 px-3 py-3">
                <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-teal)]">Quoted OTD</p>
                <p className="mt-1 text-lg font-semibold text-[var(--brand-navy)]">{formatMoney(publicAudit.quoted_otd)}</p>
              </div>
              <div className="rounded-[1rem] bg-white/70 px-3 py-3">
                <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-teal)]">Clean OTD</p>
                <p className="mt-1 text-lg font-semibold text-[var(--brand-navy)]">
                  {publicAudit.clean_otd !== null ? formatMoney(publicAudit.clean_otd) : "Needs clarification"}
                </p>
              </div>
              <div className="rounded-[1rem] bg-white/70 px-3 py-3">
                <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-teal)]">Audit state</p>
                <p className="mt-1 text-lg font-semibold text-[var(--brand-navy)]">
                  {publicAudit.suspicious_flags.length} flag{publicAudit.suspicious_flags.length === 1 ? "" : "s"} • {publicAudit.confidence_label}
                </p>
              </div>
            </div>
            <p className="mt-3 leading-7">
              Nothing has been sent to a dealer yet. Creating this request saves the audit evidence,
              imports the normalized quote context, and lets you track this quote against other dealers.
            </p>
            <p className="mt-2 leading-7">
              Audit context carried forward: clean OTD, fee flags, clarification state, and evidence
              remain attached to this workspace request.
            </p>
            {publicAudit.clarification ? (
              <p className="mt-2 leading-7">Open clarification: {publicAudit.clarification.question}</p>
            ) : null}
            <p className="mt-2 leading-7">
              Start Autopilot only when you are ready. Money, credit, title, trade, and signature decisions still require explicit buyer approval.
            </p>
          </div>
        ) : null}

        <div className="mb-6 rounded-[1.5rem] border border-[var(--border-soft)] bg-[var(--surface-muted)] p-4 text-sm text-[var(--brand-slate)]">
          <p className="font-semibold text-[var(--brand-navy)]">Guided request intake</p>
          <p className="mt-2 leading-7 text-[var(--brand-slate)]">
            Start with the shopper&apos;s market and payment plan, then lock the exact vehicle and quote boundaries before OTDZEN contacts dealers.
          </p>
        </div>

        {buyerSessionStatus === "missing" ? (
          <div className="mb-6 rounded-[1.5rem] border border-[rgba(217,119,6,0.18)] bg-[rgba(245,158,11,0.12)] p-4 text-sm text-[var(--amber-deep)]">
            <p>Buyer sign-in is required for live catalog suggestions, pricing research, and request creation.</p>
            <Link
              href={`/auth?next=${encodeURIComponent(
                publicAuditSessionId ? `/app/requests/new?public_audit=${publicAuditSessionId}` : "/app/requests/new",
              )}`}
              className="mt-3 inline-flex items-center rounded-full border border-[rgba(217,119,6,0.22)] px-3 py-1.5 text-xs font-semibold uppercase tracking-[0.16em] text-[var(--amber-deep)] transition hover:border-[rgba(217,119,6,0.35)] hover:text-[var(--amber-dark)]"
            >
              Open Buyer Access
            </Link>
          </div>
        ) : null}

        {catalogError ? (
          <div className="mb-6 rounded-[1.5rem] border border-[rgba(217,119,6,0.18)] bg-[rgba(245,158,11,0.12)] p-4 text-sm text-[var(--amber-deep)]">
            {catalogError}
          </div>
        ) : null}

        <form onSubmit={handleSubmit} className="space-y-6" noValidate>
          <StepSection
            step="1"
            icon={<MapPin className="h-5 w-5" />}
            title="Where should dealers compete?"
            summary="A city-centered market keeps the first outreach local instead of spraying the whole state."
          >
          <div className="grid grid-cols-1 gap-6 md:grid-cols-3">
            <Field
              label="Purchase state"
              help="Dealer sourcing starts here before expanding wider. Defaults to your home state."
              error={formErrors.purchase_state}
            >
              <select
                name="purchase_state"
                value={formData.purchase_state}
                onChange={handleChange}
                className={`${inputClassName} appearance-none`}
              >
                <option value="">Select state</option>
                {US_STATE_OPTIONS.map((state) => (
                  <option key={state.code} value={state.code}>
                    {state.name}
                  </option>
                ))}
              </select>
            </Field>
            <Field
              label="Primary city or local market"
              help="Dallas, Fort Worth, Austin, and similar local markets are preferred before OTDZEN widens coverage."
              error={formErrors.search_city}
            >
              <input
                name="search_city"
                value={formData.search_city}
                onChange={handleChange}
                placeholder="Dallas"
                className={inputClassName}
              />
            </Field>
            <Field
              label="Approximate expansion"
              help="OTDZEN centers the search on the selected city when supported, then falls back to local-market matching before widening further."
            >
              <select name="radius_miles" value={formData.radius_miles} onChange={handleChange} className={`${inputClassName} appearance-none`}>
                <option value="50">50-mile search radius</option>
                <option value="100">100-mile search radius</option>
                <option value="250">250-mile search radius</option>
                <option value="500">500-mile search radius</option>
              </select>
            </Field>
          </div>
          </StepSection>

          <StepSection
            step="2"
            icon={<CircleDollarSign className="h-5 w-5" />}
            title="How will the client buy?"
            summary="This affects what fees, incentives, and dealer tactics matter during quote review."
          >
            <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
              {FINANCE_MODE_OPTIONS.map((option) => {
                const selected = formData.finance_mode === option.value;
                return (
                  <button
                    key={option.value}
                    type="button"
                    onClick={() => {
                      clearFormError("finance_mode");
                      setFormData((prev) => ({ ...prev, finance_mode: option.value, msrp_cap: "", target_otd: "", walk_away_otd: "" }));
                    }}
                    className={`min-h-28 rounded-2xl border p-4 text-left transition ${
                      selected
                        ? "border-[var(--brand-teal)]/50 bg-[var(--brand-teal)]/12 text-[var(--brand-navy)]"
                        : "border-[var(--border-soft)] bg-white text-[var(--brand-slate)] hover:border-[var(--brand-teal)]/35 hover:text-[var(--brand-navy)]"
                    }`}
                    aria-pressed={selected}
                  >
                    <span className="flex items-center gap-2 text-sm font-semibold">
                      <option.icon className="h-4 w-4" />
                      {option.label}
                    </span>
                    <span className="mt-2 block text-xs leading-5 text-[var(--brand-slate)]">{option.description}</span>
                  </button>
                );
              })}
            </div>
            {formErrors.finance_mode ? (
              <p className="text-sm font-medium text-rose-800" role="alert">
                {formErrors.finance_mode}
              </p>
            ) : null}
          </StepSection>

          <StepSection
            step="3"
            icon={<CarFront className="h-5 w-5" />}
            title="Which exact vehicle?"
            summary="Pick from catalog suggestions first; manual entry stays available for rare or newly released vehicles."
          >
          <div className="grid grid-cols-1 gap-6 md:grid-cols-4">
            <Field label="Year" error={formErrors.year_range}>
              {yearOptions.length > 0 ? (
                <select
                  required
                  name="year_range"
                  value={formData.year_range}
                  onChange={handleChange}
                  className={`${inputClassName} appearance-none`}
                >
                  <option value="">Select year</option>
                  {yearOptions.map((option) => (
                    <option key={option} value={option}>
                      {option}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  required
                  name="year_range"
                  value={formData.year_range}
                  onChange={handleChange}
                  placeholder="2026"
                  className={inputClassName}
                />
              )}
            </Field>
            <Field label="Make" error={formErrors.make}>
              {makeOptions.length > 0 ? (
                <select
                  required
                  name="make"
                  value={formData.make}
                  onChange={handleChange}
                  disabled={catalogBootstrapping}
                  className={`${inputClassName} appearance-none`}
                >
                  <option value="">{catalogBootstrapping ? "Loading makes..." : "Select make"}</option>
                  {makeOptions.map((option) => (
                    <option key={option} value={option}>
                      {option}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  required
                  name="make"
                  value={formData.make}
                  onChange={handleChange}
                  placeholder="Toyota"
                  className={inputClassName}
                />
              )}
            </Field>
            <Field
              label="Model"
              error={formErrors.model}
              help={
                modelSource === "openai_model_suggestions"
                  ? "Choose a suggested model or switch to manual entry only if the catalog misses a newly released vehicle."
                  : "Use the live model list when available. Manual model entry is a fallback, not the default."
              }
            >
              <>
              {modelOptions.length > 0 ? (
                <select
                  required
                  value={modelPickerValue}
                  onChange={(event) => {
                    const value = event.target.value;
                    clearFormError("model");
                    setModelEntryMode(value === "__custom__" ? "custom" : "suggested");
                    setTrimEntryMode("suggested");
                    setFormData((prev) => ({
                      ...prev,
                      model: value === "__custom__" ? "" : value,
                      trim: "",
                      msrp_cap: "",
                      target_otd: "",
                      walk_away_otd: "",
                    }));
                  }}
                  disabled={modelsLoading || !formData.make}
                  className={`${inputClassName} appearance-none`}
                >
                  <option value="">
                    {!formData.make ? "Select make first" : modelsLoading ? "Loading models..." : "Select model"}
                  </option>
                  {modelOptions.map((option) => (
                    <option key={option} value={option}>
                      {option}
                    </option>
                  ))}
                  <option value="__custom__">Enter custom model manually</option>
                </select>
              ) : (
                <>
                  {showCustomModelInput ? (
                    <input
                      key={`model-input-${formData.year_range}-${formData.make}`}
                      required
                      name="model"
                      value={formData.model}
                      onChange={handleChange}
                      placeholder={modelsLoading ? "Loading models..." : formData.make ? "Enter model carefully" : "Select make first"}
                      disabled={modelsLoading || (!formData.make && makeOptions.length > 0)}
                      autoComplete="off"
                      className={inputClassName}
                    />
                  ) : (
                    <input
                      key={`model-placeholder-${formData.year_range}-${formData.make}`}
                      value=""
                      readOnly
                      placeholder={modelsLoading ? "Loading models..." : formData.make ? "Retry models or enter manually" : "Select make first"}
                      disabled
                      className={inputClassName}
                    />
                  )}
                </>
              )}
              {modelsLoading ? (
                <div className="mt-3 flex items-center gap-2 text-xs text-[var(--brand-teal)]">
                  <LoaderCircle className="h-4 w-4 animate-spin" />
                  <span>Finding likely models for this make and year...</span>
                </div>
              ) : null}
              {buyerSessionStatus === "present" && !modelsLoading && formData.make && modelOptions.length === 0 ? (
                <div className="mt-3 flex flex-wrap items-center gap-3 rounded-2xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
                  <span>
                    Live model suggestions are unavailable for this make and year.
                    {showCustomModelInput ? " You are in manual model mode." : " Retry first, or explicitly switch to manual entry."}
                  </span>
                  <button
                    type="button"
                    onClick={() => setModelReloadNonce((current) => current + 1)}
                    className="rounded-full border border-amber-200 bg-white px-3 py-1 font-medium uppercase tracking-[0.14em] transition hover:border-amber-300 hover:text-amber-900"
                  >
                    Retry models
                  </button>
                  {!showCustomModelInput ? (
                    <button
                      type="button"
                      onClick={() => setModelEntryMode("custom")}
                      className="rounded-full border border-[var(--border-soft)] bg-white px-3 py-1 font-medium uppercase tracking-[0.14em] text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)]/35"
                    >
                      Enter manually
                    </button>
                  ) : null}
                </div>
              ) : null}
              </>
            </Field>
            <Field
              label="Trim"
              error={formErrors.trim}
              help={
                trimSource === "openai_trim_suggestions"
                  ? "Choose a suggested trim or switch to manual entry if the vehicle is rare or newly released."
                  : "Trim stays editable in case the catalog cannot infer a rare or newly released variant."
              }
            >
              <>
                {trimOptions.length > 0 ? (
                  <select
                    value={trimPickerValue}
                    onChange={(event) => {
                      const value = event.target.value;
                      clearFormError("trim");
                      manualOverrideKeysRef.current.trimSelectionKey = value === "__custom__" ? trimSelectionKey : "";
                      setTrimEntryMode(value === "__custom__" ? "custom" : "suggested");
                      setFormData((prev) => ({
                        ...prev,
                        trim: value === "__custom__" ? "" : value,
                        msrp_cap: "",
                        target_otd: "",
                        walk_away_otd: "",
                      }));
                    }}
                    disabled={trimsLoading || !formData.model}
                    className={`${inputClassName} appearance-none`}
                  >
                    <option value="">
                      {!formData.model ? "Select model first" : trimsLoading ? "Loading trim suggestions..." : "Select trim"}
                    </option>
                    {trimOptions.map((option) => (
                      <option key={option} value={option}>
                        {option}
                      </option>
                    ))}
                    <option value="__custom__">Enter custom trim manually</option>
                  </select>
                ) : null}
                {showCustomTrimInput ? (
                  <input
                    key={`trim-input-${formData.year_range}-${formData.make}-${formData.model}`}
                    name="trim"
                    value={formData.trim}
                    onChange={handleChange}
                    placeholder={trimsLoading ? "Loading trim suggestions..." : "TRD Pro"}
                    autoComplete="off"
                    className={`${inputClassName} ${trimOptions.length > 0 ? "mt-3" : ""}`}
                  />
                ) : null}
                {trimsLoading ? (
                  <div className="mt-3 flex items-center gap-2 text-xs text-[var(--brand-teal)]">
                    <LoaderCircle className="h-4 w-4 animate-spin" />
                    <span>Finding likely trims for this vehicle...</span>
                  </div>
                ) : null}
                {buyerSessionStatus === "present" && !trimsLoading && formData.model && trimOptions.length === 0 ? (
                  <div className="mt-3 flex flex-wrap items-center gap-3 rounded-2xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
                    <span>Live trim suggestions are unavailable for this make, model, and year. Check the model name or retry.</span>
                    <button
                      type="button"
                      onClick={() => setTrimReloadNonce((current) => current + 1)}
                      className="rounded-full border border-amber-200 bg-white px-3 py-1 font-medium uppercase tracking-[0.14em] transition hover:border-amber-300 hover:text-amber-900"
                    >
                      Retry suggestions
                    </button>
                  </div>
                ) : null}
                {trimOptions.length > 0 ? (
                  <div className="mt-3">
                    <p className="mb-2 text-xs uppercase tracking-[0.18em] text-[var(--brand-slate)]">Suggested trims</p>
                    <div className="flex max-h-52 flex-wrap gap-2 overflow-y-auto pr-1">
                      {trimOptions.map((option) => {
                        const selected = option === formData.trim;
                        return (
                          <button
                            key={option}
                            type="button"
                            onClick={() => {
                              clearFormError("trim");
                              manualOverrideKeysRef.current.trimSelectionKey = "";
                              setTrimEntryMode("suggested");
                              setFormData((prev) => ({ ...prev, trim: option, msrp_cap: "", target_otd: "", walk_away_otd: "" }));
                            }}
                            className={`rounded-full border px-3 py-1.5 text-xs transition ${
                              selected
                                ? "border-[var(--brand-teal)]/50 bg-[var(--brand-teal)]/12 text-[var(--brand-navy)]"
                                : "border-[var(--border-soft)] bg-white text-[var(--brand-slate)] hover:border-[var(--brand-teal)]/30 hover:text-[var(--brand-navy)]"
                            }`}
                          >
                            {option}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                ) : null}
              </>
            </Field>
          </div>
          </StepSection>

          <StepSection
            step="4"
            icon={<CircleDollarSign className="h-5 w-5" />}
            title="What numbers should the dealer beat?"
            summary="OTDZEN suggests starting numbers when enough vehicle detail is selected, but the final ceiling stays editable."
          >
          {buyerSessionStatus === "present" && (shouldShowPricingGuide(formData) || pricingLoading || pricingGuidance || pricingError) ? (
            <div className="min-h-[18rem] rounded-[1.5rem] border border-[rgba(18,181,203,0.18)] bg-[linear-gradient(180deg,rgba(255,255,255,0.98),rgba(234,246,248,0.98))] p-5 text-sm text-[var(--brand-slate)]">
              <div className="flex flex-col gap-2 md:flex-row md:items-center md:justify-between">
                <div>
                  <p className="font-semibold text-[var(--brand-navy)]">AI pricing guide</p>
                  <p className="text-[var(--brand-slate)]">
                    Editable intake suggestions based on current U.S. web research, prioritizing dealers in your selected state and radius.
                  </p>
                </div>
                <p className="text-xs uppercase tracking-[0.22em] text-[var(--brand-teal)]">
                  {pricingCardLoading
                    ? "Researching now"
                    : pricingRefreshing
                      ? "Refreshing"
                    : pricingGuidance
                      ? `Confidence ${pricingGuidance.confidence}`
                      : shouldShowPricingGuide(formData) && !formData.trim
                        ? "Select trim"
                      : "Unavailable"}
                </p>
              </div>

              {pricingRefreshing ? (
                <div className="mt-4 rounded-2xl border border-[rgba(18,181,203,0.18)] bg-white px-4 py-3 text-sm text-[var(--brand-slate)]">
                  Refreshing pricing guidance for {formData.year_range} {formData.make} {formData.model} {formData.trim}.
                  The current numbers stay visible until the latest research finishes.
                </div>
              ) : null}

              {!formData.trim ? (
                <p className="mt-3 text-sm text-[var(--brand-slate)]">
                  Select one of the trim suggestions above to generate pricing guidance for the client.
                </p>
              ) : null}

              {pricingCardLoading ? (
                <div className="mt-4 rounded-2xl border border-[rgba(18,181,203,0.18)] bg-white p-4">
                  <div className="flex items-start gap-3">
                    <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-[var(--brand-teal)]/12 text-[var(--brand-teal)]">
                      <LoaderCircle className="h-5 w-5 animate-spin" />
                    </div>
                    <div>
                      <p className="font-medium text-[var(--brand-navy)]">Researching live pricing guidance</p>
                      <p className="text-sm text-[var(--brand-slate)]">
                        Checking current sources for {formData.year_range} {formData.make} {formData.model} {formData.trim}.
                      </p>
                    </div>
                  </div>
                  <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
                    <LoadingSuggestionCard label="Suggested MSRP Cap" />
                    <LoadingSuggestionCard label="Suggested Target Clean OTD" />
                  </div>
                </div>
              ) : null}

              {pricingGuidance?.researched_at ? (
                <p className="mt-3 text-xs text-[var(--brand-slate)]">
                  Researched {formatResearchTimestamp(pricingGuidance.researched_at)}
                </p>
              ) : null}

              {pricingGuidance?.resolved_trim ? (
                <p className="mt-3 text-sm text-[var(--brand-slate)]">
                  Pricing basis trim: <span className="text-[var(--brand-navy)]">{pricingGuidance.resolved_trim}</span>
                </p>
              ) : null}

              {pricingGuidance?.suggested_msrp_cap !== null || pricingGuidance?.suggested_target_otd !== null ? (
                <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
                  <div className="rounded-2xl border border-[var(--border-soft)] bg-white p-4">
                    <p className="text-xs uppercase tracking-[0.22em] text-[var(--brand-slate)]">Suggested MSRP Cap</p>
                    <p className="mt-2 text-2xl font-semibold text-[var(--brand-navy)]">
                      {formatSuggestedMoney(pricingGuidance?.suggested_msrp_cap)}
                    </p>
                  </div>
                  <div className="rounded-2xl border border-[var(--border-soft)] bg-white p-4">
                    <p className="text-xs uppercase tracking-[0.22em] text-[var(--brand-slate)]">Suggested Target Clean OTD</p>
                    <p className="mt-2 text-2xl font-semibold text-[var(--brand-navy)]">
                      {formatSuggestedMoney(pricingGuidance?.suggested_target_otd)}
                    </p>
                  </div>
                </div>
              ) : null}

              {pricingGuidance?.rationale.length ? (
                <ul className="mt-4 space-y-2 text-[var(--brand-slate)]">
                  {pricingGuidance.rationale.map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ul>
              ) : null}

              {pricingGuidance?.sources.length ? (
                <div className="mt-4 flex flex-wrap gap-2">
                  {pricingGuidance.sources.map((source) => (
                    <a
                      key={source.url}
                      href={source.url}
                      target="_blank"
                      rel="noreferrer"
                      className="rounded-full border border-[var(--border-soft)] bg-white px-3 py-1.5 text-xs text-[var(--brand-slate)] transition hover:border-[var(--brand-teal)]/40 hover:text-[var(--brand-navy)]"
                    >
                      {source.title}
                    </a>
                  ))}
                </div>
              ) : null}

              {pricingGuidance ? (
                <p className="mt-4 text-xs text-[var(--brand-slate)]">
                  Trim alone does not lock the exact sticker. Drivetrain, paint, and option packages can move both MSRP and discounting unless the guidance is tied to a specific local VIN.
                </p>
              ) : null}

              {pricingError ? <p className="mt-4 text-sm text-amber-800">{pricingError}</p> : null}
            </div>
          ) : null}

          <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
            <Field label="Drivetrain" help="Optional, but useful for filtering inventory and quotes.">
              <select
                name="drivetrain"
                value={formData.drivetrain}
                onChange={handleChange}
                className={`${inputClassName} appearance-none`}
              >
                {DRIVETRAIN_OPTIONS.map((option) => (
                  <option key={option.label} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </Field>
            <Field
              label="MSRP Cap ($)"
              error={formErrors.msrp_cap}
              help={
                pricingResearchActive
                  ? "Researching current sticker guidance for this exact trim."
                  : pricingGuidance?.suggested_msrp_cap !== null
                    ? `Suggested cap: ${formatSuggestedMoney(pricingGuidance?.suggested_msrp_cap)}. Editable if the client wants a different ceiling.`
                    : "Maximum acceptable sticker price for this request."
              }
            >
              <input type="number" name="msrp_cap" value={formData.msrp_cap} onChange={handleChange} placeholder="55000" className={inputClassName} />
            </Field>
          </div>

          <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
            <Field
              label="Target Clean OTD ($)"
              error={formErrors.target_otd}
              help={
                pricingResearchActive
                  ? "Researching a clean out-the-door target for the selected vehicle and purchase state."
                  : pricingGuidance?.suggested_target_otd !== null
                    ? `Suggested target: ${formatSuggestedMoney(pricingGuidance?.suggested_target_otd)} after stripping add-ons.`
                    : "The number you want after stripping suspicious add-ons."
              }
            >
              <input type="number" name="target_otd" value={formData.target_otd} onChange={handleChange} placeholder="52000" className={`${inputClassName} focus:border-emerald-300 focus:ring-emerald-300`} />
            </Field>

            <Field
              label="Walk-away OTD ($) (Optional)"
              help="The absolute ceiling price where you would walk away from the deal."
              error={formErrors.walk_away_otd}
            >
              <input type="number" name="walk_away_otd" value={formData.walk_away_otd} onChange={handleChange} placeholder="53500" className={inputClassName} />
            </Field>
          </div>
          </StepSection>

          <StepSection
            step="5"
            icon={<Palette className="h-5 w-5" />}
            title="What preferences would change the deal?"
            summary="Pick model-specific paint names when available, then add must-haves or exclusions that affect sticker or outreach."
          >
            <div className="space-y-4 rounded-[1.5rem] border border-[var(--border-soft)] bg-white p-4">
              <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <p className="font-semibold text-[var(--brand-navy)]">Exterior color</p>
                  <p className="mt-1 text-sm leading-6 text-[var(--brand-slate)]">
                    {colorOptions.length > 0
                      ? "Choose one or more official paint names for this model, or leave color open."
                      : "Color choices appear after make and model are selected."}
                  </p>
                </div>
                {colorsLoading ? (
                  <div className="flex items-center gap-2 text-xs text-[var(--brand-teal)]">
                    <LoaderCircle className="h-4 w-4 animate-spin" />
                    <span>Loading colors</span>
                  </div>
                ) : colorOptions.length > 0 ? (
                  <p className="text-xs uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                    {colorSource === "official_color_override" ? "Official palette" : "Catalog palette"}
                  </p>
                ) : null}
              </div>

              {colorOptions.length > 0 ? (
                <>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={clearColorPreferences}
                      className={`rounded-full border px-3 py-1.5 text-xs transition ${
                        selectedColorPreferences.length === 0
                          ? "border-[var(--brand-teal)]/50 bg-[var(--brand-teal)]/12 text-[var(--brand-navy)]"
                          : "border-[var(--border-soft)] bg-white text-[var(--brand-slate)] hover:border-[var(--brand-teal)]/30 hover:text-[var(--brand-navy)]"
                      }`}
                    >
                      Open to color
                    </button>
                    {colorOptions.map((color) => {
                      const selected = selectedColorPreferences.some((entry) => entry.toLocaleLowerCase() === color.toLocaleLowerCase());
                      return (
                        <button
                          key={color}
                          type="button"
                          onClick={() => toggleColorPreference(color)}
                          className={`rounded-full border px-3 py-1.5 text-xs transition ${
                            selected
                              ? "border-[var(--brand-teal)]/50 bg-[var(--brand-teal)]/12 text-[var(--brand-navy)]"
                              : "border-[var(--border-soft)] bg-white text-[var(--brand-slate)] hover:border-[var(--brand-teal)]/30 hover:text-[var(--brand-navy)]"
                          }`}
                          aria-pressed={selected}
                        >
                          {color}
                        </button>
                      );
                    })}
                  </div>
                  <Field label="Selected colors / color note" help="Selected paint names stay editable; add any shopper wording that the chips do not cover.">
                    <textarea
                      name="color_preferences"
                      value={formData.color_preferences}
                      onChange={handleChange}
                      rows={2}
                      placeholder="Prefer lighter colors; avoid black interiors if known."
                      className={`${inputClassName} resize-none`}
                    />
                  </Field>
                </>
              ) : (
                <div>
                  {buyerSessionStatus === "present" && !colorsLoading && formData.model ? (
                    <div className="mb-3 flex flex-wrap items-center gap-3 rounded-2xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
                      <span>Model-specific colors are unavailable right now. Enter the shopper&apos;s words and OTDZEN will preserve them.</span>
                      <button
                        type="button"
                        onClick={() => setColorReloadNonce((current) => current + 1)}
                        className="rounded-full border border-amber-200 bg-white px-3 py-1 font-medium uppercase tracking-[0.14em] transition hover:border-amber-300 hover:text-amber-900"
                      >
                        Retry colors
                      </button>
                    </div>
                  ) : null}
                  <Field label="Color Preferences" help="Optional. Separate colors with commas or new lines if the client cares about paint.">
                    <textarea
                      name="color_preferences"
                      value={formData.color_preferences}
                      onChange={handleChange}
                      rows={3}
                      placeholder="Wind Chill Pearl, Storm Cloud"
                      className={`${inputClassName} resize-none`}
                    />
                  </Field>
                </div>
              )}
            </div>

            <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
              <Field
                label="Must-haves and exclusions"
                help="Use this for packages, roof, seats, protection products, or anything that changes the sticker."
              >
                <textarea
                  name="option_constraints"
                  value={formData.option_constraints}
                  onChange={handleChange}
                  rows={4}
                  placeholder={"Must have cold weather package\nNo moonroof\nNo mandatory protection package"}
                  className={`${inputClassName} resize-none`}
                />
              </Field>
              <Field label="Buyer notes" help="Context the agent should preserve in dealer messaging.">
                <textarea
                  name="notes"
                  value={formData.notes}
                  onChange={handleChange}
                  rows={4}
                  placeholder="Ready to buy this week. Trade-in will be handled separately."
                  className={`${inputClassName} resize-none`}
                />
              </Field>
            </div>
          </StepSection>

          <StepSection
            step="6"
            icon={<MessageSquareText className="h-5 w-5" />}
            title="Should OTDZEN text request updates?"
            summary="Email remains the main record. Text updates require an explicit opt-in for this request."
          >
            <div className="rounded-[1.5rem] border border-[var(--border-soft)] bg-white p-4">
              <Field
                label="Mobile phone for this request (optional)"
                help="You can provide a mobile number without opting in to SMS. OTDZEN will not send request texts unless the box below is checked."
                error={formErrors.buyer_sms_phone}
              >
                <input
                  name="buyer_sms_phone"
                  type="tel"
                  autoComplete="tel"
                  value={formData.buyer_sms_phone}
                  onChange={handleChange}
                  placeholder="214-555-0188"
                  className={inputClassName}
                />
              </Field>
              <div className="mt-3">
                <SmsConsentCheckbox
                  id="request-sms-opt-in"
                  checked={formData.sms_opt_in}
                  onChange={handleSmsOptInChange}
                />
              </div>
            </div>
          </StepSection>

          <div className="rounded-[1.5rem] border border-[var(--border-soft)] bg-[var(--surface-muted)] p-4 text-sm text-[var(--brand-slate)]">
            <p className="font-semibold text-[var(--brand-navy)]">What happens next</p>
            <ul className="mt-3 space-y-2 text-[var(--brand-slate)]">
              <li>The imported public audit stays attached as evidence and fills the first target clean OTD.</li>
              <li>Dealer conversations and outreach stay policy-gated, with buyer approval required for money, credit, title, trade, or signature moments.</li>
              <li>Autopilot readiness becomes visible on the request detail page so you can decide when to proceed.</li>
            </ul>
          </div>

          {formErrors.form ? (
            <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm font-medium text-rose-800" role="alert">
              {formErrors.form}
            </div>
          ) : null}

          <button
            type="submit"
            disabled={loading || buyerSessionStatus !== "present"}
            className="w-full rounded-[1.4rem] border border-transparent bg-[var(--brand-teal)] py-4 text-lg font-semibold text-white transition hover:bg-[var(--teal-bright)] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {loading
              ? "Starting request..."
              : buyerSessionStatus !== "present"
                ? "Buyer Sign-In Required"
                : "Start request"}
          </button>
        </form>
      </div>
    </div>
  );
}

function Field({
  label,
  children,
  help,
  error,
}: {
  label: string;
  children: React.ReactNode;
  help?: string;
  error?: string;
}) {
  return (
    <div className="space-y-2">
      <label className="text-sm font-medium text-[var(--brand-navy)]">{label}</label>
      {children}
      {error ? (
        <p className="text-sm font-medium text-rose-800" role="alert">
          {error}
        </p>
      ) : null}
      {help ? <p className="text-xs leading-6 text-[var(--brand-slate)]">{help}</p> : null}
    </div>
  );
}

function StepSection({
  step,
  title,
  summary,
  icon,
  children,
}: {
  step: string;
  title: string;
  summary: string;
  icon: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <section className="rounded-[1.5rem] border border-[var(--border-soft)] bg-[rgba(255,255,255,0.78)] p-4 sm:p-5">
      <div className="mb-5 flex items-start gap-3">
        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-[var(--brand-teal)]/12 text-[var(--brand-teal)]">
          {icon}
        </div>
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[var(--brand-teal)]">Step {step}</p>
          <h2 className="mt-1 text-lg font-semibold text-[var(--brand-navy)]">{title}</h2>
          <p className="mt-1 text-sm leading-6 text-[var(--brand-slate)]">{summary}</p>
        </div>
      </div>
      <div className="space-y-6">{children}</div>
    </section>
  );
}

function LoadingSuggestionCard({ label }: { label: string }) {
  return (
    <div className="rounded-2xl border border-[var(--border-soft)] bg-[var(--surface-muted)] p-4">
      <p className="text-xs uppercase tracking-[0.22em] text-[var(--brand-slate)]">{label}</p>
      <div className="mt-3 h-8 w-36 animate-pulse rounded-full bg-white" />
      <div className="mt-2 h-3 w-24 animate-pulse rounded-full bg-[rgba(15,23,42,0.08)]" />
    </div>
  );
}

function buildTrimSelectionKey(year: string, make: string, model: string) {
  return [year, make, model].join("|");
}

function buildPricingSelectionKey(
  purchaseState: string,
  year: string,
  make: string,
  model: string,
  trim: string,
  financeMode: string,
  radiusMiles: string,
) {
  return [purchaseState, year, make, model, trim, financeMode, radiusMiles].join("|");
}

function shouldShowPricingGuide(formData: {
  purchase_state: string;
  year_range: string;
  make: string;
  model: string;
  finance_mode: string;
}) {
  return Boolean(formData.purchase_state && formData.year_range && formData.make && formData.model);
}

function toSuggestedInputValue(value: number) {
  return `${Math.round(value)}`;
}

function formatSuggestedMoney(value: number | null | undefined) {
  if (value === null || value === undefined) {
    return "Pending";
  }
  return `$${Math.round(value).toLocaleString()}`;
}

function formatMoney(value: number | null | undefined) {
  if (value === null || value === undefined) {
    return "--";
  }
  return `$${Math.round(value).toLocaleString()}`;
}

function formatResearchTimestamp(value: string) {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return value;
  }
  return parsed.toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

function buildPublicAuditImportNote(audit: PublicQuoteAuditResponse) {
  const noteLines = [`Imported public quote audit session ${audit.audit_session_id ?? "unknown"}`];

  if (audit.dealer_name) {
    noteLines.push(`Dealer seen in quote: ${audit.dealer_name}`);
  }
  if (audit.clean_otd !== null) {
    noteLines.push(`Clean OTD from public audit: ${formatMoney(audit.clean_otd)}`);
  }
  if (audit.suspicious_flags.length > 0) {
    noteLines.push(`Flags: ${audit.suspicious_flags.slice(0, 3).map((flag) => flag.title).join("; ")}`);
  }
  if (audit.clarification?.question) {
    noteLines.push(`Clarification still needed: ${audit.clarification.question}`);
  }

  return noteLines.join("\n");
}

function parseConstraintInput(value: string) {
  return value
    .split(/[\n,]+/)
    .map((entry) => entry.trim())
    .filter(Boolean);
}

const inputClassName =
  "w-full rounded-2xl border border-[var(--border-soft)] bg-[var(--surface-ice)] px-4 py-2.5 text-[var(--brand-navy)] transition focus:border-[rgba(18,181,203,0.35)] focus:outline-none focus:ring-2 focus:ring-[rgba(18,181,203,0.14)]";
