using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
using Xunit;

namespace OrdersApi.Tests;

public class OrderEndpointsTests : IClassFixture<WebApplicationFactory<Program>>
{
    private readonly HttpClient _client;

    public OrderEndpointsTests(WebApplicationFactory<Program> factory)
    {
        _client = factory.WithWebHostBuilder(b => b.UseEnvironment("Development")).CreateClient();
    }

    [Fact]
    public async Task Healthz_ReturnsHealthyStatus()
    {
        var response = await _client.GetAsync("/healthz");
        var raw = await response.Content.ReadAsStringAsync();
        Assert.True(response.StatusCode == HttpStatusCode.OK, $"Expected 200, got {response.StatusCode}: {raw}");

        var body = JsonSerializer.Deserialize<JsonElement>(raw);
        Assert.Equal("healthy", body.GetProperty("status").GetString());
        Assert.Equal("orders-dotnet", body.GetProperty("service").GetString());
    }

    [Fact]
    public async Task GetOrder_KnownSeedOrder_ReturnsDeterministicPayload()
    {
        var response = await _client.GetAsync("/api/orders/ORD-1001?delayMs=0");
        Assert.Equal(HttpStatusCode.OK, response.StatusCode);

        var body = await response.Content.ReadFromJsonAsync<JsonElement>();
        Assert.Equal("ORD-1001", body.GetProperty("order_id").GetString());
        Assert.Equal("McKesson Specialty Health", body.GetProperty("customer_name").GetString());
        Assert.Equal("orders-dotnet", body.GetProperty("source_service").GetString());
        Assert.Equal(0, body.GetProperty("simulated_delay_ms").GetInt32());
    }

    [Fact]
    public async Task GetOrder_DynamicOrder_IsDeterministicAcrossCalls()
    {
        var first = await _client.GetFromJsonAsync<JsonElement>("/api/orders/ORD-7777?delayMs=0");
        var second = await _client.GetFromJsonAsync<JsonElement>("/api/orders/ORD-7777?delayMs=0");

        Assert.Equal(first.GetProperty("net_amount").GetDecimal(), second.GetProperty("net_amount").GetDecimal());
        Assert.Equal(first.GetProperty("quantity").GetInt32(), second.GetProperty("quantity").GetInt32());
    }

    [Fact]
    public async Task GetOrder_MissingPrefix_ReturnsNotFound()
    {
        var response = await _client.GetAsync("/api/orders/MISSING-999?delayMs=0");
        Assert.Equal(HttpStatusCode.NotFound, response.StatusCode);
    }
}
