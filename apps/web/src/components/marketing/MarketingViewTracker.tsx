"use client";

import { useEffect } from "react";
import {
  type GrowthEventName,
  type GrowthEventProperties,
  trackGrowthEvent,
} from "@/lib/growth-events";

export function MarketingViewTracker({
  eventName,
  eventProperties,
}: {
  eventName: GrowthEventName;
  eventProperties?: GrowthEventProperties;
}) {
  useEffect(() => {
    trackGrowthEvent(eventName, eventProperties);
  }, [eventName, eventProperties]);

  return null;
}
