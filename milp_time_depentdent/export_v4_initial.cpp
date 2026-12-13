#define main v4_cli_main
#include "tabubu_TimeDependent_v4.cpp"
#undef main

int main(int argc, char* argv[]) {
    if (argc != 4) {
        std::cerr << "Usage: export_v4_initial INSTANCE.txt TRUCKS DRONES\n";
        return 1;
    }
    try {
        const std::string instance = argv[1];
        const std::string stem = instance.substr(0, instance.size() - 4);
        input(instance);
        h = std::stoi(argv[2]);
        d = std::stoi(argv[3]);
        if (h < 0 || d < 0 || h + d == 0) {
            throw std::runtime_error("Fleet sizes must be nonnegative with at least one vehicle");
        }

        update_tabu_tenures();
        compute_distance_matrices(loc);
        drone_distance_matrix = distance_matrix;
        CFG_TRUCK_VMAX_FILE = stem + ".vmax_ij.txt";
        CFG_TRUCK_THETA_FILE = stem + ".theta_ijl.txt";
        configure_time_segment_boundaries();
        configure_time_dependent_truck_speed_model();
        update_served_by_drone();

        constexpr unsigned seed = 42;
        search_rng.seed(seed);
        std::srand(seed);
        reset_penalty_coefficients();
        Solution initial = recalculate_solution(generate_initial_solution_v3(seed));
        if (!check_solution_integrity(initial)) {
            throw std::runtime_error("v4 construction did not produce a complete set of routes");
        }

        std::cout << "INITIAL " << std::setprecision(17) << initial.total_makespan
                  << ' ' << is_feasible_solution(initial) << '\n';
        auto print_fleet = [](const char* kind, const vvi& routes) {
            for (int v = 0; v < static_cast<int>(routes.size()); ++v) {
                for (const auto& trip : split_trips(routes[v])) {
                    std::cout << kind << ' ' << v << " 0";
                    for (const int customer : trip) std::cout << ' ' << customer;
                    std::cout << " 0\n";
                }
            }
        };
        print_fleet("truck", initial.truck_routes);
        print_fleet("drone", initial.drone_routes);
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
