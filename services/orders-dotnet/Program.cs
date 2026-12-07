using System.Collections.Concurrent;

var builder = WebApplication.CreateBuilder(args);

builder.Logging.ClearProviders();
builder.Logging.AddJsonConsole(options =>
{
    options.IncludeScopes = true;
    options.TimestampFormat = "yyyy-MM-ddTHH:mm:ss.fffZ";
    options.UseUtcTimestamp = true;
});

var app = builder.Build();

var defaultDelayMs = int.TryParse(
    Environment.GetEnvironmentVariable("SIMULATED_DELAY_MS"),
    out var parsedDelay
) ? parsedDelay : 120;

var seedOrders = new ConcurrentDictionary<string, OrderRecord>(StringComparer.OrdinalIgnoreCase)
{
    ["ORD-1001"] = new OrderRecord(
        "ORD-1001",
        "CUST-001",
        "McKesson Specialty Health",
        "Keytruda 100mg/4mL Vial",
        12,
        65040.00m,
        "Settled",
        "Delivered"
    ),
    ["ORD-1002"] = new OrderRecord(
        "ORD-1002",
        "CUST-004",
        "Mayo Clinic Pharmacy Services",
        "Ocrevus 300mg/10mL",
        6,
        40500.00m,
        "Invoiced",
        "In Transit"
    ),
    ["ORD-1003"] = new OrderRecord(
        "ORD-1003",
        "CUST-007",
        "CVS Specialty Infusion",
        "HumiraPen 40mg/0.4mL",
        20,
        63000.00m,
        "Settled",
        "Delivered"
    )
};

app.MapGet("/healthz", (ILogger<Program> logger) =>
{
    logger.LogInformation("Health check probed for orders-dotnet");
    return Results.Ok(new
    {
        status = "healthy",
        service = "orders-dotnet",
        timestamp = DateTimeOffset.UtcNow
    });
});

app.MapGet("/api/orders/{id}", async (string id, int? delayMs, ILogger<Program> logger) =>
{
    var effectiveDelay = Math.Clamp(delayMs ?? defaultDelayMs, 0, 5000);
    if (effectiveDelay > 0)
    {
        await Task.Delay(effectiveDelay);
    }

    if (id.StartsWith("MISSING", StringComparison.OrdinalIgnoreCase) ||
        id.StartsWith("UNKNOWN", StringComparison.OrdinalIgnoreCase))
    {
        logger.LogWarning("Order {OrderId} not found", id);
        return Results.NotFound(new { error = $"Order '{id}' not found" });
    }

    var order = seedOrders.GetOrAdd(id, orderId =>
    {
        var hash = Math.Abs(orderId.GetHashCode(StringComparison.OrdinalIgnoreCase));
        var qty = (hash % 15) + 1;
        var unitPrice = 1250.00m;
        return new OrderRecord(
            orderId.ToUpperInvariant(),
            $"CUST-{(hash % 90) + 100}",
            "Enterprise Hospital Network",
            "Oncology Biologic Pack",
            qty,
            qty * unitPrice,
            "Invoiced",
            "Processing"
        );
    });

    logger.LogInformation("Served order {OrderId} with simulatedDelayMs={DelayMs}", order.OrderId, effectiveDelay);
    return Results.Ok(new
    {
        order_id = order.OrderId,
        customer_id = order.CustomerId,
        customer_name = order.CustomerName,
        product_name = order.ProductName,
        quantity = order.Quantity,
        net_amount = order.NetAmount,
        billing_status = order.BillingStatus,
        shipment_status = order.ShipmentStatus,
        simulated_delay_ms = effectiveDelay,
        source_service = "orders-dotnet"
    });
});

app.Run();

public record OrderRecord(
    string OrderId,
    string CustomerId,
    string CustomerName,
    string ProductName,
    int Quantity,
    decimal NetAmount,
    string BillingStatus,
    string ShipmentStatus
);

public partial class Program { }
