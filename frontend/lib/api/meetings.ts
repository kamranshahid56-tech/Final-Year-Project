import { apiPost } from "./client";
import type { MeetingWebhookResponse } from "@/types/meeting";

export async function scheduleMeeting(
  propertyId: string
): Promise<MeetingWebhookResponse> {
  return apiPost<MeetingWebhookResponse>("/meetings/schedule", {
    property_id: propertyId,
  });
}
