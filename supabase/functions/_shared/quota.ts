export const DEFAULT_PLAN = "free";
export const DEFAULT_QUOTA = 1000;

function monthStartIso(now: Date): string {
  return new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), 1)).toISOString();
}

export async function checkQuota(owner: string, db: any): Promise<{ allowed: boolean; plan: string; quota: number; used: number; unavailable: boolean }> {
  const { data: planRow, error: planError } = await db.from("user_plans").select("plan,monthly_call_quota").eq("owner", owner).maybeSingle();
  if (planError) return { allowed: false, plan: DEFAULT_PLAN, quota: DEFAULT_QUOTA, used: 0, unavailable: true };
  const plan = !planRow || typeof planRow.plan !== "string" ? DEFAULT_PLAN : planRow.plan;
  const quota = !planRow || !Number.isInteger(planRow.monthly_call_quota) ? DEFAULT_QUOTA : planRow.monthly_call_quota;
  const { count, error: countError } = await db.from("model_calls").select("id", { count: "exact", head: true }).eq("owner", owner).gte("created_at", monthStartIso(new Date()));
  if (countError || typeof count !== "number") return { allowed: false, plan, quota, used: 0, unavailable: true };
  const used = count;
  const exhausted = used >= quota;
  return { allowed: !exhausted, plan, quota, used, unavailable: false };
}
