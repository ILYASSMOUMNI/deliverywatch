import 'package:deliverywatch_customer/customer_api.dart';
import 'package:deliverywatch_customer/main.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

class TimelineApi extends CustomerApi {
  bool confirmed = false;

  @override
  Future<CustomerOrder> order(String id) async => CustomerOrder(
    id: id,
    status: confirmed ? 'Receipt confirmed' : 'Delivered',
    promisedAt: DateTime(2018, 7, 18),
    source: 'olist',
    canConfirm: !confirmed,
    timeline: [
      TimelineEvent(
        'update',
        'Delivery checked by staff.',
        DateTime(2026, 12, 4),
      ),
    ],
  );

  @override
  Future<CustomerOrder> confirm(String id) {
    confirmed = true;
    return order(id);
  }
}

void main() {
  testWidgets('opens the customer sign-in screen', (tester) async {
    await tester.pumpWidget(const DeliveryWatchApp());

    expect(find.text('DeliveryWatch'), findsOneWidget);
    expect(find.text('Email'), findsOneWidget);
    expect(find.text('Password'), findsOneWidget);
    expect(find.text('Sign in'), findsOneWidget);
  });

  testWidgets('shows a published update and confirms receipt', (tester) async {
    final api = TimelineApi();
    addTearDown(api.close);
    await tester.pumpWidget(
      MaterialApp(
        home: TimelineScreen(api: api, orderId: 'OL-000001'),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Delivery checked by staff.'), findsOneWidget);
    await tester.tap(find.text('Confirm receipt'));
    await tester.pumpAndSettle();
    expect(find.text('Receipt confirmed'), findsOneWidget);
  });
}
