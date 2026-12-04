import 'package:deliverywatch_customer/main.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  testWidgets('opens the customer sign-in screen', (tester) async {
    await tester.pumpWidget(const DeliveryWatchApp());

    expect(find.text('DeliveryWatch'), findsOneWidget);
    expect(find.text('Email'), findsOneWidget);
    expect(find.text('Password'), findsOneWidget);
    expect(find.text('Sign in'), findsOneWidget);
  });
}
