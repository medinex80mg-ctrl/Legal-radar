
import Stripe from "https://esm.sh/stripe@17.7.0?target=deno";
import { createClient } from "https://esm.sh/@supabase/supabase-js@2";

const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { ...corsHeaders, "Content-Type": "application/json" },
  });

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") {
    return new Response("ok", { headers: corsHeaders });
  }

  if (req.method !== "POST") {
    return json({ error: "Método no permitido." }, 405);
  }

  try {
    const supabaseUrl = Deno.env.get("SUPABASE_URL");
    const anonKey = Deno.env.get("SUPABASE_ANON_KEY");
    const serviceKey = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY");
    const stripeKey = Deno.env.get("STRIPE_SECRET_KEY");
    const siteUrl = Deno.env.get("SITE_URL");

    if (!supabaseUrl || !anonKey || !serviceKey || !stripeKey || !siteUrl) {
      return json({ error: "Configuración del servidor incompleta." }, 500);
    }

    const authorization = req.headers.get("Authorization");
    if (!authorization?.startsWith("Bearer ")) {
      return json({ error: "Autenticación requerida." }, 401);
    }

    const authClient = createClient(supabaseUrl, anonKey, {
      global: { headers: { Authorization: authorization } },
      auth: { persistSession: false },
    });

    const { data: authData, error: authError } =
      await authClient.auth.getUser();

    if (authError || !authData.user) {
      return json({ error: "Sesión no válida." }, 401);
    }

    const user = authData.user;

    const body = await req.json();
    const planKey = body.plan_key;
    const interval = body.interval;
    const bundleKeys = body.bundle_keys ?? [];

    if (
      typeof planKey !== "string" ||
      !["month", "year"].includes(interval) ||
      !Array.isArray(bundleKeys) ||
      bundleKeys.length > 5 ||
      !bundleKeys.every((key) => typeof key === "string")
    ) {
      return json({ error: "Solicitud de contratación no válida." }, 400);
    }

    if (new Set(bundleKeys).size !== bundleKeys.length) {
      return json({ error: "Hay packs duplicados." }, 400);
    }

    if (planKey === "enterprise") {
      return json({
        error: "Enterprise requiere una propuesta comercial personalizada.",
      }, 400);
    }

    const admin = createClient(supabaseUrl, serviceKey, {
      auth: { persistSession: false },
    });

    const { data: plan, error: planError } = await admin
      .from("billing_plans")
      .select("*")
      .eq("plan_key", planKey)
      .eq("active", true)
      .single();

    if (planError || !plan) {
      return json({ error: "Plan no disponible." }, 404);
    }

    const planPriceId =
      interval === "year"
        ? plan.annual_stripe_price_id
        : plan.monthly_stripe_price_id;

    if (!planPriceId) {
      return json({
        error: "El precio de Stripe de este plan todavía no está configurado.",
      }, 409);
    }

    const lineItems = [{ price: planPriceId, quantity: 1 }];

    if (bundleKeys.length > 0) {
      const { data: bundles, error: bundleError } = await admin
        .from("billing_bundles")
        .select("*")
        .in("bundle_key", bundleKeys)
        .eq("active", true);

      if (bundleError || !bundles || bundles.length !== bundleKeys.length) {
        return json({ error: "Uno o varios packs no están disponibles." }, 400);
      }

      for (const bundle of bundles) {
        const compatiblePlans = bundle.compatible_plans;

        if (
          !Array.isArray(compatiblePlans) ||
          !compatiblePlans.includes(planKey)
        ) {
          return json({
            error: `El pack ${bundle.name} no es compatible con este plan.`,
          }, 400);
        }

        const priceId =
          interval === "year"
            ? bundle.annual_stripe_price_id
            : bundle.monthly_stripe_price_id;

        if (!priceId) {
          return json({
            error: `El precio de Stripe del pack ${bundle.name} no está configurado.`,
          }, 409);
        }

        lineItems.push({ price: priceId, quantity: 1 });
      }
    }

    const stripe = new Stripe(stripeKey, {
      httpClient: Stripe.createFetchHttpClient(),
    });

    const session = await stripe.checkout.sessions.create({
      mode: "subscription",
      payment_method_types: ["card"],
      line_items: lineItems,
      customer_email: user.email,
      allow_promotion_codes: true,
      success_url: `${siteUrl}/?checkout=success`,
      cancel_url: `${siteUrl}/?checkout=cancelled`,
      client_reference_id: user.id,
      metadata: {
        user_id: user.id,
        plan_key: planKey,
        interval,
        bundle_keys: JSON.stringify(bundleKeys),
      },
      subscription_data: {
        metadata: {
          user_id: user.id,
          plan_key: planKey,
          interval,
          bundle_keys: JSON.stringify(bundleKeys),
        },
      },
    });

    return json({ checkout_url: session.url });
  } catch (error) {
    console.error("Checkout error:", error);
    return json({ error: "No se pudo iniciar la contratación." }, 500);
  }
});
