import { api } from "@/lib/api/client";
import type { AppNotification, Paginated } from "@/types/domain";

export const notificationsApi = {
  list: () => api<Paginated<AppNotification>>("/notifications/", { query: { page_size: 20 } }),
  unreadCount: () => api<{ unread: number }>("/notifications/unread-count/"),
  markRead: (id: string) => api<AppNotification>(`/notifications/${id}/read/`, { method: "POST" }),
  markAllRead: () => api<{ unread: number }>("/notifications/read-all/", { method: "POST" }),
};
