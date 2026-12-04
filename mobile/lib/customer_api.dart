import 'dart:convert';
import 'dart:io';

class CustomerApi {
  CustomerApi({HttpClient? client}) : _client = client ?? HttpClient() {
    _client.connectionTimeout = const Duration(seconds: 8);
  }

  static const _base = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: 'http://10.0.2.2:8080',
  );
  final HttpClient _client;
  String? _token;

  Future<dynamic> _request(
    String path, {
    String method = 'GET',
    Map<String, String>? body,
    Map<String, String>? query,
  }) async {
    final base = _base.replaceFirst(RegExp(r'/+$'), '');
    final uri = Uri.parse('$base/api/$path').replace(queryParameters: query);
    final request = await _client.openUrl(method, uri);
    request.headers.set(HttpHeaders.acceptHeader, 'application/json');
    if (_token != null) {
      request.headers.set(HttpHeaders.authorizationHeader, 'Bearer $_token');
    }
    if (body != null) {
      request.headers.contentType = ContentType.json;
      request.write(jsonEncode(body));
    }
    final response = await request.close().timeout(const Duration(seconds: 20));
    final content = await response
        .transform(utf8.decoder)
        .join()
        .timeout(const Duration(seconds: 20));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      final detail = _errorDetail(content);
      throw ApiException(detail ?? 'Request failed (${response.statusCode}).');
    }
    return jsonDecode(content);
  }

  String? _errorDetail(String content) {
    try {
      final value = jsonDecode(content);
      return value is Map && value['detail'] is String
          ? value['detail'] as String
          : null;
    } on FormatException {
      return null;
    }
  }

  Future<void> signIn(String email, String password) async {
    final data =
        await _request(
              'login',
              method: 'POST',
              body: {
                'email': email.trim(),
                'password': password,
                'portal': 'customer',
              },
            )
            as Map<String, dynamic>;
    if (data['role'] != 'customer') {
      throw const ApiException('Use a customer account to sign in.');
    }
    _token = data['token'] as String;
  }

  void signOut() => _token = null;

  Future<List<CustomerOrder>> orders(String search) async {
    final data =
        await _request('customer/orders', query: {'q': search.trim()})
            as List<dynamic>;
    return data.map((row) => CustomerOrder.fromJson(row)).toList();
  }

  Future<CustomerOrder> order(String id) async {
    final data = await _request('customer/orders/${Uri.encodeComponent(id)}');
    return CustomerOrder.fromJson(data);
  }

  Future<CustomerOrder> confirm(String id) async {
    final data = await _request(
      'customer/orders/${Uri.encodeComponent(id)}/receipt',
      method: 'POST',
    );
    return CustomerOrder.fromJson(data);
  }

  void close() => _client.close(force: true);
}

class ApiException implements Exception {
  const ApiException(this.message);
  final String message;

  @override
  String toString() => message;
}

class CustomerOrder {
  const CustomerOrder({
    required this.id,
    required this.status,
    required this.promisedAt,
    required this.source,
    required this.canConfirm,
    required this.timeline,
  });

  factory CustomerOrder.fromJson(Map<String, dynamic> json) => CustomerOrder(
    id: json['order_id'] as String,
    status: json['status'] as String,
    promisedAt: DateTime.parse(json['promised_at'] as String),
    source: json['source'] as String,
    canConfirm: json['can_confirm'] as bool,
    timeline: (json['timeline'] as List<dynamic>? ?? const [])
        .map((row) => TimelineEvent.fromJson(row))
        .toList(),
  );

  final String id;
  final String status;
  final DateTime promisedAt;
  final String source;
  final bool canConfirm;
  final List<TimelineEvent> timeline;
}

class TimelineEvent {
  const TimelineEvent(this.kind, this.message, this.date);

  factory TimelineEvent.fromJson(Map<String, dynamic> json) => TimelineEvent(
    json['kind'] as String,
    json['message'] as String,
    DateTime.parse(json['created_at'] as String),
  );

  final String kind;
  final String message;
  final DateTime date;
}
