import 'package:flutter/material.dart';

import 'customer_api.dart';

const _teal = Color(0xff0d6b58);
const _deep = Color(0xff102b2a);

void main() => runApp(const DeliveryWatchApp());

class DeliveryWatchApp extends StatefulWidget {
  const DeliveryWatchApp({super.key});

  @override
  State<DeliveryWatchApp> createState() => _DeliveryWatchAppState();
}

class _DeliveryWatchAppState extends State<DeliveryWatchApp> {
  final _api = CustomerApi();
  bool _signedIn = false;

  @override
  void dispose() {
    _api.close();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => MaterialApp(
    title: 'DeliveryWatch',
    theme: ThemeData(
      colorScheme: ColorScheme.fromSeed(seedColor: _teal),
      scaffoldBackgroundColor: const Color(0xffeef5f2),
      inputDecorationTheme: const InputDecorationTheme(
        border: OutlineInputBorder(),
        filled: true,
        fillColor: Colors.white,
      ),
      useMaterial3: true,
    ),
    home: _signedIn
        ? OrdersScreen(
            api: _api,
            onSignOut: () {
              _api.signOut();
              setState(() => _signedIn = false);
            },
          )
        : LoginScreen(
            api: _api,
            onSignIn: () => setState(() => _signedIn = true),
          ),
  );
}

class LoginScreen extends StatefulWidget {
  const LoginScreen({super.key, required this.api, required this.onSignIn});

  final CustomerApi api;
  final VoidCallback onSignIn;

  @override
  State<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends State<LoginScreen> {
  final _form = GlobalKey<FormState>();
  final _email = TextEditingController();
  final _password = TextEditingController();
  String? _error;
  bool _busy = false;

  @override
  void dispose() {
    _email.dispose();
    _password.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!_form.currentState!.validate() || _busy) return;
    setState(() {
      _error = null;
      _busy = true;
    });
    try {
      await widget.api.signIn(_email.text, _password.text);
      if (mounted) widget.onSignIn();
    } catch (error) {
      if (mounted) setState(() => _error = error.toString());
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    body: SafeArea(
      child: Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(24),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 460),
            child: Form(
              key: _form,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const Align(
                    alignment: Alignment.centerLeft,
                    child: CircleAvatar(
                      radius: 26,
                      backgroundColor: _teal,
                      foregroundColor: Colors.white,
                      child: Icon(Icons.local_shipping_outlined),
                    ),
                  ),
                  const SizedBox(height: 18),
                  Text(
                    'DeliveryWatch',
                    style: Theme.of(context).textTheme.headlineMedium,
                  ),
                  const SizedBox(height: 4),
                  const Text(
                    'Sign in to see your deliveries and order updates.',
                  ),
                  const SizedBox(height: 28),
                  TextFormField(
                    controller: _email,
                    keyboardType: TextInputType.emailAddress,
                    autofillHints: const [AutofillHints.email],
                    decoration: const InputDecoration(labelText: 'Email'),
                    validator: (value) {
                      final login = value?.trim() ?? '';
                      if (login.toLowerCase() == 'test' ||
                          login.contains('@')) {
                        return null;
                      }
                      return 'Enter your email or test.';
                    },
                  ),
                  const SizedBox(height: 12),
                  TextFormField(
                    controller: _password,
                    obscureText: true,
                    autofillHints: const [AutofillHints.password],
                    decoration: const InputDecoration(labelText: 'Password'),
                    onFieldSubmitted: (_) => _submit(),
                    validator: (value) => value == null || value.isEmpty
                        ? 'Enter your password.'
                        : null,
                  ),
                  if (_error case final error?)
                    Padding(
                      padding: const EdgeInsets.only(top: 12),
                      child: Text(
                        error,
                        style: TextStyle(
                          color: Theme.of(context).colorScheme.error,
                        ),
                      ),
                    ),
                  const SizedBox(height: 16),
                  FilledButton(
                    onPressed: _busy ? null : _submit,
                    child: Text(_busy ? 'Signing in…' : 'Sign in'),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    ),
  );
}

class OrdersScreen extends StatefulWidget {
  const OrdersScreen({super.key, required this.api, required this.onSignOut});

  final CustomerApi api;
  final VoidCallback onSignOut;

  @override
  State<OrdersScreen> createState() => _OrdersScreenState();
}

class _OrdersScreenState extends State<OrdersScreen> {
  final _search = TextEditingController();
  late Future<List<CustomerOrder>> _orders;

  @override
  void initState() {
    super.initState();
    _orders = widget.api.orders('');
  }

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  Future<void> _refresh() async {
    final updated = widget.api.orders(_search.text);
    setState(() => _orders = updated);
    try {
      await updated;
    } catch (_) {
      // FutureBuilder renders the request error.
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: const Text('My orders'),
      actions: [
        IconButton(
          onPressed: _refresh,
          tooltip: 'Refresh orders',
          icon: const Icon(Icons.refresh),
        ),
        IconButton(
          onPressed: widget.onSignOut,
          tooltip: 'Sign out',
          icon: const Icon(Icons.logout),
        ),
      ],
    ),
    body: SafeArea(
      child: Column(
        children: [
          Padding(
            padding: const EdgeInsets.all(16),
            child: TextField(
              controller: _search,
              textInputAction: TextInputAction.search,
              onSubmitted: (_) => _refresh(),
              decoration: InputDecoration(
                labelText: 'Find your order',
                suffixIcon: IconButton(
                  tooltip: 'Search by order ID',
                  onPressed: _refresh,
                  icon: const Icon(Icons.search),
                ),
              ),
            ),
          ),
          Expanded(
            child: FutureBuilder<List<CustomerOrder>>(
              future: _orders,
              builder: (context, snapshot) {
                if (snapshot.connectionState != ConnectionState.done) {
                  return const Center(child: CircularProgressIndicator());
                }
                if (snapshot.hasError) {
                  return FetchError(error: snapshot.error!, retry: _refresh);
                }
                final orders = snapshot.data!;
                if (orders.isEmpty) {
                  return const Center(child: Text('No orders found.'));
                }
                return RefreshIndicator(
                  onRefresh: _refresh,
                  child: ListView.builder(
                    physics: const AlwaysScrollableScrollPhysics(),
                    padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                    itemCount: orders.length,
                    itemBuilder: (context, index) {
                      final order = orders[index];
                      final promised = MaterialLocalizations.of(
                        context,
                      ).formatMediumDate(order.promisedAt);
                      return Card(
                        child: ListTile(
                          leading: const Icon(
                            Icons.inventory_2_outlined,
                            color: _teal,
                          ),
                          title: Text(order.id),
                          subtitle: Text(
                            '${order.status} · Promised $promised',
                          ),
                          trailing: const Icon(Icons.chevron_right),
                          onTap: () => Navigator.of(context).push(
                            MaterialPageRoute<void>(
                              builder: (_) => TimelineScreen(
                                api: widget.api,
                                orderId: order.id,
                              ),
                            ),
                          ),
                        ),
                      );
                    },
                  ),
                );
              },
            ),
          ),
        ],
      ),
    ),
  );
}

class TimelineScreen extends StatefulWidget {
  const TimelineScreen({super.key, required this.api, required this.orderId});

  final CustomerApi api;
  final String orderId;

  @override
  State<TimelineScreen> createState() => _TimelineScreenState();
}

class _TimelineScreenState extends State<TimelineScreen> {
  late Future<CustomerOrder> _order;
  bool _confirming = false;

  @override
  void initState() {
    super.initState();
    _order = widget.api.order(widget.orderId);
  }

  Future<void> _refresh() async {
    final updated = widget.api.order(widget.orderId);
    setState(() => _order = updated);
    try {
      await updated;
    } catch (_) {
      // FutureBuilder renders the request error.
    }
  }

  Future<void> _confirm() async {
    setState(() => _confirming = true);
    try {
      final confirmed = await widget.api.confirm(widget.orderId);
      if (mounted) setState(() => _order = Future.value(confirmed));
    } catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text(error.toString())));
      }
    } finally {
      if (mounted) setState(() => _confirming = false);
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(
      title: Text(widget.orderId),
      actions: [
        IconButton(
          tooltip: 'Refresh timeline',
          onPressed: _refresh,
          icon: const Icon(Icons.refresh),
        ),
      ],
    ),
    body: FutureBuilder<CustomerOrder>(
      future: _order,
      builder: (context, snapshot) {
        if (snapshot.connectionState != ConnectionState.done) {
          return const Center(child: CircularProgressIndicator());
        }
        if (snapshot.hasError) {
          return FetchError(error: snapshot.error!, retry: _refresh);
        }
        final order = snapshot.data!;
        final locale = MaterialLocalizations.of(context);
        return RefreshIndicator(
          onRefresh: _refresh,
          child: ListView(
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.all(16),
            children: [
              Card(
                color: _deep,
                child: Padding(
                  padding: const EdgeInsets.all(18),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        order.status,
                        style: Theme.of(
                          context,
                        ).textTheme.titleLarge?.copyWith(color: Colors.white),
                      ),
                      const SizedBox(height: 6),
                      Text(
                        'Promised ${locale.formatFullDate(order.promisedAt)}',
                        style: const TextStyle(color: Color(0xffc2e7db)),
                      ),
                    ],
                  ),
                ),
              ),
              if (order.source != 'fixture')
                const Padding(
                  padding: EdgeInsets.all(8),
                  child: Text(
                    'Historical order replay · Customer actions are simulated.',
                  ),
                ),
              const SizedBox(height: 12),
              Text(
                'Delivery timeline',
                style: Theme.of(context).textTheme.titleLarge,
              ),
              const SizedBox(height: 8),
              for (final event in order.timeline.reversed)
                Card(
                  child: ListTile(
                    leading: Icon(
                      event.kind == 'update'
                          ? Icons.chat_bubble_outline
                          : Icons.check_circle_outline,
                      color: _teal,
                    ),
                    title: Text(event.message),
                    subtitle: Text(locale.formatFullDate(event.date)),
                  ),
                ),
              if (order.canConfirm) ...[
                const SizedBox(height: 16),
                FilledButton.icon(
                  onPressed: _confirming ? null : _confirm,
                  icon: const Icon(Icons.task_alt),
                  label: Text(_confirming ? 'Confirming…' : 'Confirm receipt'),
                ),
              ],
            ],
          ),
        );
      },
    ),
  );
}

class FetchError extends StatelessWidget {
  const FetchError({super.key, required this.error, required this.retry});

  final Object error;
  final VoidCallback retry;

  @override
  Widget build(BuildContext context) => Center(
    child: Padding(
      padding: const EdgeInsets.all(24),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(error.toString(), textAlign: TextAlign.center),
          const SizedBox(height: 12),
          OutlinedButton(onPressed: retry, child: const Text('Try again')),
        ],
      ),
    ),
  );
}
